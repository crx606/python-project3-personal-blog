"""覆盖项目三作业要求与全部扩展功能的自动化测试。"""

from decimal import Decimal
import json
import re

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase
from django.urls import reverse

from .forms import EditPostForm, NewPostForm
from .models import (
    ArticleFavorite, BlogPost, Category, Comment, FriendLink, GuestbookMessage,
    MediaItem, MusicTrack, Notification, SiteSettings, Subscriber,
    UserFollow, UserProfile, WishGame,
)
from .utils import render_markdown

User = get_user_model()
PASSWORD = 'test-password-2026'


class BlogProjectTests(TestCase):
    """作业核心验收规则。"""

    def setUp(self):
        self.mina = User.objects.create_user(username='mina', password=PASSWORD)
        self.kai = User.objects.create_user(username='kai', password=PASSWORD)
        self.post = BlogPost.objects.create(
            title='原始标题', text='原始全文内容。', owner=self.mina,
        )

    # 作业第 2 页：公开首页
    def test_homepage_is_public_and_shows_author_and_dated_posts(self):
        response = self.client.get(reverse('index'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Yaegaki Erika')  # 作者介绍
        self.assertContains(response, '原始标题')
        self.assertContains(response, '原始全文内容。')
        self.assertContains(response, '年')  # 中文日期
        self.assertContains(response, reverse('post_detail', args=[self.post.id]))
        self.assertEqual(list(response.context['posts']), [self.post])

    def test_posts_sorted_by_date_newest_first(self):
        earlier = BlogPost.objects.create(
            title='更早的文章', text='更早的正文', owner=self.mina
        )
        BlogPost.objects.filter(pk=earlier.pk).update(
            date_added=self.post.date_added.replace(year=2020)
        )
        response = self.client.get(reverse('index'))
        titles = [p.title for p in response.context['posts']]
        self.assertEqual(titles, ['原始标题', '更早的文章'])

    def test_post_detail_is_public(self):
        response = self.client.get(reverse('post_detail', args=[self.post.id]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '原始全文内容。')

    # 作业第 3 页：两个独立表单
    def test_two_separate_forms_are_used(self):
        self.assertIsNot(NewPostForm, EditPostForm)
        self.assertEqual(NewPostForm.Meta.fields,
                         ['title', 'cover', 'text', 'categories', 'is_encrypted'])
        self.assertEqual(EditPostForm.Meta.fields,
                         ['title', 'cover', 'text', 'categories', 'is_encrypted'])

    # 作业第 4 页：游客必须登录才能发布或编辑
    def test_guest_is_redirected_to_login_for_new_post(self):
        url = reverse('new_post')
        response = self.client.get(url)
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse('login'), response.url)
        self.assertIn('next=' + url, response.url)

        post_response = self.client.post(url, {'title': '非法', 'text': '非法'})
        self.assertEqual(post_response.status_code, 302)
        self.assertEqual(BlogPost.objects.count(), 1)

    def test_guest_is_redirected_to_login_for_edit_post(self):
        url = reverse('edit_post', args=[self.post.id])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse('login'), response.url)

    # 作业第 3、4 页：Mina 发布并编辑自己的文章
    def test_author_can_publish_post_and_owner_persists(self):
        self.client.login(username='mina', password=PASSWORD)
        response = self.client.post(
            reverse('new_post'),
            {'title': 'Mina 的新文章', 'text': '通过 NewPostForm 发布。'},
        )
        self.assertEqual(response.status_code, 302)
        created = BlogPost.objects.get(title='Mina 的新文章')
        self.assertEqual(created.owner, self.mina)

        # 从数据库重新读取，确认文章与作者都仍保留
        reloaded = BlogPost.objects.get(pk=created.pk)
        self.assertEqual(reloaded.owner.username, 'mina')
        self.assertEqual(reloaded.text, '通过 NewPostForm 发布。')
        self.assertIsNotNone(reloaded.date_added)

    def test_author_edit_preloads_existing_values_and_updates_same_post(self):
        self.client.login(username='mina', password=PASSWORD)
        url = reverse('edit_post', args=[self.post.id])

        get_response = self.client.get(url)
        self.assertEqual(get_response.status_code, 200)
        self.assertEqual(get_response.context['form'].initial['title'], '原始标题')
        self.assertEqual(get_response.context['form'].initial['text'], '原始全文内容。')

        post_response = self.client.post(
            url, {'title': '更新后的标题', 'text': '更新后的正文'}
        )
        self.assertEqual(post_response.status_code, 302)
        self.assertEqual(post_response.url, reverse('post_detail', args=[self.post.id]))

        self.assertEqual(BlogPost.objects.count(), 1)  # 仍是同一条记录
        self.post.refresh_from_db()
        self.assertEqual(self.post.title, '更新后的标题')
        self.assertEqual(self.post.text, '更新后的正文')
        self.assertEqual(self.post.owner, self.mina)

    # 作业第 4 页：Kai 不能编辑 Mina 的文章
    def test_other_account_cannot_edit_minas_post(self):
        self.client.login(username='kai', password=PASSWORD)
        url = reverse('edit_post', args=[self.post.id])

        get_response = self.client.get(url)
        self.assertEqual(get_response.status_code, 403)
        self.assertContains(get_response, 'Change refused', status_code=403)

        post_response = self.client.post(
            url, {'title': '篡改标题', 'text': '篡改正文'}
        )
        self.assertEqual(post_response.status_code, 403)

        self.post.refresh_from_db()
        self.assertEqual(self.post.title, '原始标题')  # 数据库未被改动
        self.assertEqual(self.post.text, '原始全文内容。')
        self.assertEqual(self.post.owner, self.mina)

    def test_admin_can_access_blogpost_list(self):
        admin = User.objects.create_superuser(username='root', password=PASSWORD)
        self.client.force_login(admin)
        response = self.client.get('/admin/blogs/blogpost/')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '原始标题')


class BlogFeatureTests(TestCase):
    """扩展功能测试。"""

    def setUp(self):
        self.mina = User.objects.create_user(username='mina', password=PASSWORD, is_superuser=True, is_staff=True)
        cat = Category.objects.create(name='技术')
        self.p1 = BlogPost.objects.create(
            title='文章甲', text='## 第一节\n\n正文甲\n\n## 第二节\n\n更多内容',
            owner=self.mina, views=100,
        )
        self.p1.categories.add(cat)
        self.p2 = BlogPost.objects.create(
            title='文章乙', text='正文乙，包含关键词 Django', owner=self.mina, views=5,
        )

    def test_sort_by_views(self):
        response = self.client.get(reverse('index'), {'sort': 'views'})
        titles = [p.title for p in response.context['posts']]
        self.assertEqual(titles, ['文章甲', '文章乙'])

    def test_sort_by_likes(self):
        # 文章乙点赞更多时，按点赞量排在前面
        BlogPost.objects.filter(pk=self.p2.pk).update(likes=9)
        response = self.client.get(reverse('index'), {'sort': 'likes'})
        titles = [p.title for p in response.context['posts']]
        self.assertEqual(titles, ['文章乙', '文章甲'])
        self.assertContains(response, '按点赞量')
        self.assertEqual(response.context['sort'], 'likes')
        # 点赞数相同时按阅读量、时间回退排序
        BlogPost.objects.filter(pk=self.p2.pk).update(likes=0)
        response = self.client.get(reverse('index'), {'sort': 'likes'})
        self.assertEqual([p.title for p in response.context['posts']], ['文章甲', '文章乙'])

    def test_filter_by_category(self):
        r1 = self.client.get(reverse('index'), {'category': Category.objects.get(name='技术').slug})
        self.assertEqual([p.title for p in r1.context['posts']], ['文章甲'])

    def test_full_text_search(self):
        response = self.client.get(reverse('index'), {'q': 'Django'})
        self.assertEqual([p.title for p in response.context['posts']], ['文章乙'])

    def test_markdown_and_toc_generation(self):
        html, toc = render_markdown(self.p1.text)
        self.assertIn('<h2', html)
        self.assertIn('<strong>', render_markdown('**加粗**')[0])
        self.assertEqual(len(toc), 2)
        self.assertEqual(toc[0][2], '第一节')

    def test_views_increment_on_detail(self):
        before = self.p2.views
        self.client.get(reverse('post_detail', args=[self.p2.id]))
        self.p2.refresh_from_db()
        self.assertEqual(self.p2.views, before + 1)

    def test_prev_and_next_post(self):
        response = self.client.get(reverse('post_detail', args=[self.p1.id]))
        self.assertEqual(response.context['next_post'], self.p2)
        self.assertIsNone(response.context['prev_post'])

    def test_like_post_toggle(self):
        """点赞可取消：再次点击即取消，点赞数随之加减。"""
        url = reverse('like_post', args=[self.p1.id])
        r1 = self.client.post(url)
        self.assertEqual(r1.status_code, 200)
        d1 = json.loads(r1.content)
        self.assertTrue(d1['ok'])
        self.assertTrue(d1['liked'])
        self.assertEqual(d1['likes'], 1)
        r2 = self.client.post(url)
        d2 = json.loads(r2.content)
        self.assertTrue(d2['ok'])
        self.assertFalse(d2['liked'])
        self.assertEqual(d2['likes'], 0)
        self.p1.refresh_from_db()
        self.assertEqual(self.p1.likes, 0)

    def test_comment_system(self):
        url = reverse('post_detail', args=[self.p1.id])
        response = self.client.post(url, {
            'action': 'comment', 'author': '访客', 'content': '写得真好',
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Comment.objects.count(), 1)
        self.assertEqual(Comment.objects.first().content, '写得真好')
        # 游客昵称被忽略，自动使用「游客+数字」
        self.assertRegex(Comment.objects.first().author, r'^游客\d+$')

    def test_guest_comment_identity_stable_and_no_nickname_field(self):
        """未登录游客不显示昵称输入框，身份为稳定的「游客+数字」。"""
        url = reverse('post_detail', args=[self.p1.id])
        detail = self.client.get(url)
        self.assertContains(detail, '的身份发表评论')
        self.assertNotContains(detail, 'id="id_author"')
        m = re.search(r'游客(\d+)', detail.content.decode())
        self.assertIsNotNone(m)
        first_no = m.group(1)
        self.client.post(url, {'action': 'comment', 'author': '伪造名字', 'content': '第一条'})
        self.client.post(url, {'action': 'comment', 'content': '第二条'})
        authors = list(Comment.objects.values_list('author', flat=True))
        self.assertEqual(authors, [f'游客{first_no}', f'游客{first_no}'])

    def test_logged_in_comment_uses_username(self):
        """登录用户以账号名身份发表评论，忽略表单伪造的昵称。"""
        self.client.login(username='mina', password=PASSWORD)
        url = reverse('post_detail', args=[self.p1.id])
        self.client.post(url, {'action': 'comment', 'author': '随便填', 'content': '站主留言'})
        self.assertEqual(Comment.objects.get().author, 'mina')

    def test_comment_reply(self):
        """评论可回复，parent 指向被回复的评论。"""
        url = reverse('post_detail', args=[self.p1.id])
        self.client.post(url, {'action': 'comment', 'content': '第一条'})
        root = Comment.objects.get()
        self.client.post(url, {
            'action': 'comment', 'content': '回复你', 'parent_id': root.id,
        })
        reply = Comment.objects.exclude(pk=root.pk).get()
        self.assertEqual(reply.parent, root)
        detail = self.client.get(url)
        self.assertContains(detail, '回复 @' + root.author)

    def test_comment_like_toggle(self):
        """评论点赞可取消，且与文章点赞相互独立。"""
        c = Comment.objects.create(post=self.p1, author='访客', content='好文')
        url = reverse('like_comment', args=[c.id])
        r1 = self.client.post(url)
        self.assertEqual(r1.status_code, 200)
        d1 = json.loads(r1.content)
        self.assertTrue(d1['ok'] and d1['liked'])
        self.assertEqual(d1['likes'], 1)
        # 详情页应回显已点赞状态
        detail = self.client.get(reverse('post_detail', args=[self.p1.id]))
        self.assertIn(c.id, detail.context['liked_comment_ids'])
        r2 = self.client.post(url)
        d2 = json.loads(r2.content)
        self.assertTrue(d2['ok'])
        self.assertFalse(d2['liked'])
        self.assertEqual(d2['likes'], 0)
        c.refresh_from_db()
        self.assertEqual(c.likes, 0)

    def test_comment_like_rejects_get_and_hidden(self):
        c = Comment.objects.create(post=self.p1, author='访客', content='好文', is_approved=False)
        self.assertEqual(self.client.get(reverse('like_comment', args=[c.id])).status_code, 405)
        self.assertEqual(self.client.post(reverse('like_comment', args=[c.id])).status_code, 404)

    def test_guestbook(self):
        response = self.client.post(reverse('guestbook'), {'author': '路人', 'content': '来打卡'})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(GuestbookMessage.objects.count(), 1)

    def test_friend_link_application(self):
        response = self.client.post(reverse('friends'), {
            'name': '测试友链', 'url': 'https://example.com', 'description': '不错',
        })
        self.assertEqual(response.status_code, 302)
        link = FriendLink.objects.get(name='测试友链')
        self.assertEqual(link.status, 'pending')  # 待审核

    def test_collections_page(self):
        self.client.force_login(self.mina)
        MediaItem.objects.create(kind='book', title='测试书', rating=5, owner=self.mina)
        response = self.client.get(reverse('collections'), {'kind': 'book'})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '测试书')

    def test_encrypted_post_requires_password(self):
        post = BlogPost.objects.create(
            title='私密笔记', text='机密内容XYZ', owner=self.mina, is_encrypted=True,
        )
        post.set_password('secret123')
        post.save()
        url = reverse('post_detail', args=[post.id])
        r1 = self.client.get(url)
        self.assertNotContains(r1, '机密内容XYZ')
        self.assertContains(r1, '这篇文章已加密')
        r2 = self.client.post(url, {'action': 'unlock', 'password': 'secret123'})
        self.assertContains(r2, '机密内容XYZ')

    def test_subscribe(self):
        response = self.client.post(reverse('subscribe'), {'email': 'fan@example.com'})
        self.assertEqual(response.status_code, 302)
        self.assertTrue(Subscriber.objects.filter(email='fan@example.com').exists())

    def test_api_posts(self):
        response = self.client.get(reverse('api_posts'), {'sort': 'views'})
        self.assertEqual(response.status_code, 200)
        data = json.loads(response.content)
        self.assertEqual(data['count'], 2)
        self.assertEqual(data['posts'][0]['title'], '文章甲')
        self.assertEqual(data['posts'][0]['category'], '技术')
        self.assertNotIn('tags', data['posts'][0])

    def test_api_posts_sorted_by_likes(self):
        BlogPost.objects.filter(pk=self.p2.pk).update(likes=9)
        response = self.client.get(reverse('api_posts'), {'sort': 'likes'})
        data = json.loads(response.content)
        self.assertEqual(data['sort'], 'likes')
        self.assertEqual([p['title'] for p in data['posts']], ['文章乙', '文章甲'])

    def test_about_and_edit_profile(self):
        self.assertContains(self.client.get(reverse('about')), 'Yaegaki Erika')
        self.client.login(username='mina', password=PASSWORD)
        response = self.client.post(reverse('about_edit'), {
            'author_name': '新名字', 'author_bio': '新的自我介绍',
            'author_avatar': 'N', 'location': '上海', 'email': '', 'github': '',
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(SiteSettings.get().author_name, '新名字')


class GameScoreTests(TestCase):
    """游戏评分查询（VNDB + Bangumi）测试，打桩外部接口避免依赖网络。"""

    def test_game_scores_page_renders(self):
        response = self.client.get(reverse('game_scores'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '游戏资料')
        self.assertContains(response, 'VNDB')
        self.assertContains(response, 'Bangumi')

    def test_game_scores_with_mocked_apis(self):
        from unittest.mock import patch

        vndb_resp = {'ok': True, 'error': '', 'items': [
            {'title': 'Saya no Uta', 'original': '沙耶の唄', 'score': 7.85, 'votes': 25070,
             'date': '2003-12-26', 'length': '约 6 小时 15 分钟', 'developers': ['NITRO PLUS'],
             'cover': 'https://t.vndb.org/cv/68/93368.jpg', 'description': 'A story about Saya.',
             'tags': ['Horror', 'Mystery'],
             'relations': [{'title': 'Saya no Uta - Derangement', 'relation': 'alt',
                            'url': 'https://vndb.org/v22591'}],
             'url': 'https://vndb.org/v97'},
        ]}
        bgm_resp = {'ok': True, 'error': '', 'items': [
            {'title': 'CLANNAD', 'original': 'CLANNAD', 'score': 8.8,
             'votes': 1234, 'date': '2004-04-28', 'length': '', 'developers': ['Key'],
             'cover': 'https://bgmimg.anibt.net/pic/cover/l/c5/1c/13.jpg',
             'description': '催泪恋爱游戏', 'tags': ['Galgame', '催泪'],
             'relations': [], 'url': 'https://bgm.tv/subject/1'},
        ]}
        with patch('blogs.views.search_vndb', return_value=vndb_resp), \
             patch('blogs.views.search_bangumi', return_value=bgm_resp), \
             patch('blogs.views.search_nextmoe_works', return_value={
                 'ok': True, 'items': [], 'error': ''}):
            response = self.client.get(reverse('game_scores'), {'q': 'Saya'})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Saya no Uta')
        self.assertContains(response, '25070 人评分')
        self.assertContains(response, '原名：沙耶の唄')
        self.assertContains(response, '约 6 小时 15 分钟')
        self.assertContains(response, 'NITRO PLUS')
        self.assertContains(response, '关联游戏')
        self.assertContains(response, '游戏简介')
        self.assertContains(response, 'Horror')
        self.assertContains(response, '/game-cover/?url=https%3A//t.vndb.org/cv/68/93368.jpg')
        self.assertContains(response, 'CLANNAD')
        self.assertContains(response, '1234 人评分')

    def test_game_api_helpers(self):
        """测试时长格式化与 BBCode 清理工具。"""
        from blogs.game_api import _format_length, _clean_bbcode
        self.assertEqual(_format_length(375), '约 6 小时 15 分钟')
        self.assertEqual(_format_length(120), '约 2 小时')
        self.assertEqual(_format_length(30), '约 30 分钟')
        self.assertEqual(_format_length(None), '')
        self.assertEqual(_clean_bbcode('[b]Hello[/b]  [i]world[/i]'), 'Hello world')

    def test_game_scores_api_json(self):
        from unittest.mock import patch

        with patch('blogs.views.search_vndb', return_value={
                'ok': True, 'error': '', 'items': [
                    {'title': 'Test VN', 'score': 8.0, 'votes': 100,
                     'date': '2020-01-01', 'url': 'https://vndb.org/v1'},
                ]}), \
             patch('blogs.views.search_bangumi', return_value={
                'ok': True, 'error': '', 'items': []}), \
             patch('blogs.views.search_nextmoe_works', return_value={
                'ok': True, 'error': '', 'items': [
                    {'id': '3167', 'title': '想和小日向柚月共度初夜！', 'original': '小日向柚月',
                     'ratings': {'egs': {'score': 72, 'votes': 62, 'scale': 100},
                                 'vndb': {'score': 6.3, 'votes': 24, 'scale': 10},
                                 'bangumi': {'score': 6.5, 'votes': 60, 'scale': 10}}},
                ]}):
            response = self.client.get(reverse('api_game_scores'), {'q': 'Test'})
        self.assertEqual(response.status_code, 200)
        data = json.loads(response.content)
        self.assertEqual(data['q'], 'Test')
        self.assertEqual(data['vndb'][0]['score'], 8.0)
        self.assertEqual(data['vndb'][0]['votes'], 100)
        self.assertEqual(data['erogamescape'][0]['score'], 72)
        self.assertEqual(data['erogamescape'][0]['votes'], 62)

    def test_game_api_error_degrades_gracefully(self):
        from unittest.mock import patch
        import urllib.error

        with patch('blogs.game_api._post_json',
                   side_effect=urllib.error.URLError('offline')), \
             patch('blogs.game_api._nextmoe_get',
                   side_effect=urllib.error.URLError('offline')):
            result = self.client.get(reverse('game_scores'), {'q': 'AnyGame'})
        self.assertEqual(result.status_code, 200)
        self.assertContains(result, '暂时无法访问')

    def test_codex_game_card_renders(self):
        """资料卡：游戏卡片展示三源评分、简介、标签、角色与所属作品跳转。"""
        from unittest.mock import patch

        work = {
            'ok': True, 'id': '3167', 'title': '想和小日向柚月共度初夜！',
            'original': '小日向柚月と初夜したいっ！', 'code': 'v56633',
            'cover': 'https://image.kungal.iloveren.link/aa/bb/cover.webp',
            'ratings': {'egs': {'score': 72, 'votes': 62, 'scale': 100},
                        'vndb': {'score': 6.3, 'votes': 24, 'scale': 10},
                        'bangumi': {'score': 6.5, 'votes': 60, 'scale': 10}},
            'date': '2025-06-27', 'developers': ['ユニゾンシフト'],
            'publishers': ['ユニゾンシフト'], 'platforms': ['Windows'],
            'status': '已发售', 'engines': [], 'age_rating': 'PC 18+', 'olang': '日语',
            'intro': '作品介绍……', 'intro_machine': True,
            'tags': ['青梅', '纯爱', '温泉'],
            'characters': [{'id': '18787', 'name': '小日向柚月', 'role': '主角'}],
            'staff': [{'role': '脚本', 'names': ['逢花 ひとは']}],
            'voices': ['歩サラ', '葉月ひかり'], 'version_span': '6 版 · 2025-06-20',
            'length': '约 8 小时 15 分钟', 'relations': [],
            'links': {'vndb': 'https://vndb.org/v56633', 'bangumi': '', 'erogamescape': ''},
            'error': '',
        }
        with patch('blogs.views.search_nextmoe_works', return_value={
                'ok': True, 'items': [{'id': '3167', 'title': work['title']}], 'error': ''}), \
             patch('blogs.views.get_nextmoe_work', return_value=work):
            response = self.client.get(reverse('codex'), {'mode': 'game', 'q': '小日向柚月'})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '想和小日向柚月共度初夜！')
        self.assertContains(response, 'EGS 72 · VNDB 6.3 · BGM 6.5')
        self.assertContains(response, 'EGS 62 票 · VNDB 24 票 · BGM 60 票')
        self.assertContains(response, 'v56633')
        self.assertContains(response, 'PC 18+')
        self.assertContains(response, '温泉')
        self.assertContains(response, 'mode=character&char=18787')
        self.assertContains(response, '/game-cover/?url=https%3A//image.kungal.iloveren.link/aa/bb/cover.webp')

    def test_codex_character_card_renders(self):
        """资料卡：角色档案展示生日、三围、CV、属性与所属作品跳转游戏搜索。"""
        from unittest.mock import patch

        character = {
            'ok': True, 'id': '204335', 'name': '上月柑南', 'latin': 'Koutsuki Kanna',
            'code': 'c24596', 'image': 'https://image.kungal.iloveren.link/11/22/av.webp',
            'birthday': '10 月 1 日', 'zodiac': '天秤座', 'days_to_birthday': 280,
            'gender': '女性', 'height': '163cm', 'measurements': '93/58/88',
            'blood_type': 'AB', 'voices': ['海原エレナ'],
            'intro': '主人公的班级同学，若叶的随从。',
            'works': [{'id': '1233', 'title': '花咲work spring！',
                       'original': '花咲ワークスプリング！', 'cover': '', 'role': '主角'}],
            'traits': ['黑色', '长发', '女仆装'],
            'links': {'vndb': 'https://vndb.org/c24596'},
            'error': '',
        }
        with patch('blogs.views.search_nextmoe_characters', return_value={
                'ok': True, 'items': [{'id': '204335', 'name': '上月柑南'}], 'error': ''}), \
             patch('blogs.views.get_nextmoe_character', return_value=character):
            response = self.client.get(reverse('codex'), {'mode': 'character', 'q': '上月柑南'})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '人物档案 / CHARACTER PROFILE')
        self.assertContains(response, '上月柑南')
        self.assertContains(response, 'Koutsuki Kanna')
        self.assertContains(response, 'c24596')
        self.assertContains(response, '10 月 1 日')
        self.assertContains(response, '93/58/88')
        self.assertContains(response, '天秤座')
        self.assertContains(response, '距生日 280 天')
        self.assertContains(response, '海原エレナ')
        self.assertContains(response, '角色属性（共 3 项）')
        self.assertContains(response, 'mode=game&work=1233')  # 所属作品跳转到游戏资料卡

    def test_game_cover_proxy_whitelist(self):
        """封面代理仅允许白名单域名，NextMoe CDN 允许、任意域名拒绝。"""
        from unittest.mock import patch
        self.assertEqual(self.client.get(reverse('game_cover'), {'url': 'https://evil.example/a.jpg'}).status_code, 400)
        with patch('blogs.views.urllib.request.urlopen') as mock_open:
            mock_open.return_value.__enter__.return_value.headers = {'Content-Type': 'image/webp'}
            mock_open.return_value.__enter__.return_value.read.return_value = b'RIFF'
            ok = self.client.get(reverse('game_cover'), {
                'url': 'https://image.kungal.iloveren.link/22/a8/avatar.webp'})
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok['Content-Type'], 'image/webp')

    def test_codex_api_json(self):
        from unittest.mock import patch

        with patch('blogs.views.search_nextmoe_characters', return_value={
                'ok': True, 'items': [{'id': '204335', 'name': '上月柑南'}], 'error': ''}):
            response = self.client.get(reverse('api_codex'), {'mode': 'character', 'q': '上月柑南'})
        self.assertEqual(response.status_code, 200)
        data = json.loads(response.content)
        self.assertEqual(data['mode'], 'character')
        self.assertEqual(data['items'][0]['name'], '上月柑南')

    def test_nextmoe_helpers(self):
        """测试星座、距生日天数与三源评分整理工具。"""
        from blogs.game_api import _zodiac, _days_to_birthday, _nextmoe_ratings
        self.assertEqual(_zodiac(10, 1), '天秤座')
        self.assertEqual(_zodiac(1, 15), '摩羯座')
        self.assertEqual(_zodiac(12, 25), '摩羯座')
        self.assertIsNone(_days_to_birthday('bad'))
        r = _nextmoe_ratings([
            {'source': 'erogamescape', 'score': 72, 'vote_count': 62},
            {'source': 'vndb', 'score': 6.34, 'vote_count': 24},
            {'source': 'bangumi', 'score': 6.5, 'vote_count': 60},
        ])
        self.assertEqual(r['egs']['score'], 72.0)
        self.assertEqual(r['vndb']['score'], 6.34)
        self.assertEqual(r['bangumi']['votes'], 60)

    def test_codex_work_card_clickable_tag_staff_voice(self):
        """游戏卡的标签 / 脚本 / 插画 / 声优均带可点击的档案入口。"""
        from unittest.mock import patch

        work = {
            'ok': True, 'id': '3167', 'title': '想和小日向柚月共度初夜！',
            'original': 'orig', 'code': 'v56633', 'cover': '',
            'ratings': {'egs': {'score': 72, 'votes': 62, 'scale': 100},
                        'vndb': {'score': 6.3, 'votes': 24, 'scale': 10},
                        'bangumi': {'score': 6.5, 'votes': 60, 'scale': 10}},
            'date': '2025-06-27', 'developers': [], 'publishers': [],
            'platforms': [], 'status': '已发售', 'engines': [], 'age_rating': 'PC 18+',
            'olang': '日语', 'intro': '', 'intro_machine': False,
            'tags': ['青梅', '温泉'],
            'tag_items': [{'id': '699', 'name': '青梅'}, {'id': '900', 'name': '温泉'}],
            'characters': [],
            'staff': [{'role': '脚本', 'names': ['逢花 ひとは'],
                       'people': [{'id': '117384', 'name': '逢花 ひとは'}]},
                      {'role': '插画', 'names': ['白恵 りえ'],
                       'people': [{'id': '20001', 'name': '白恵 りえ'}]}],
            'voices': ['葉月ひかり'],
            'voice_items': [{'id': '30017', 'name': '葉月ひかり'}],
            'version_span': '', 'length': '', 'relations': [],
            'links': {'egs': '', 'vndb': '', 'bangumi': ''}, 'error': '',
        }
        with patch('blogs.views.get_nextmoe_work', return_value=work):
            response = self.client.get(reverse('codex'), {'mode': 'game', 'work': '3167'})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'mode=tag&tag=699')
        self.assertContains(response, 'mode=tag&tag=900')
        self.assertContains(response, 'mode=person&person=117384')
        self.assertContains(response, 'mode=person&person=20001')
        self.assertContains(response, 'mode=person&person=30017')

    def test_codex_tag_profile_renders(self):
        """标签档案展示标签信息与相关作品，并可跳回游戏资料卡。"""
        from unittest.mock import patch

        tag = {
            'ok': True, 'id': '699', 'name': '青梅竹马', 'work_count': 1590,
            'intro': '青梅竹马题材', 'parents': [], 'children': [{'id': '791', 'name': '主人公的幼驯染女主角'}],
            'works': [{'id': '13', 'title': '水月', 'original': '水月 -すいげつ-',
                       'cover': '', 'date': '2002-04-26',
                       'ratings': {'egs': {'score': 82.0, 'votes': 53, 'scale': 100},
                                   'vndb': {'score': 7.64, 'votes': 75, 'scale': 10},
                                   'bangumi': {'score': 7.0, 'votes': 137, 'scale': 10}}}],
            'error': '',
        }
        with patch('blogs.views.get_nextmoe_tag', return_value=tag):
            response = self.client.get(reverse('codex'), {'mode': 'tag', 'tag': '699'})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '标签档案 / TAG PROFILE')
        self.assertContains(response, '青梅竹马')
        self.assertContains(response, 'mode=game&work=13')
        self.assertContains(response, 'mode=tag&tag=791')

    def test_codex_person_profile_renders(self):
        """制作人员档案展示简介、原站链接与参与作品及职责。"""
        from unittest.mock import patch

        person = {
            'ok': True, 'id': '30017', 'name': '葉月ひかり', 'latin': 'Hazuki Hikari',
            'aliases': [], 'intro': '新人声優', 'intro_machine': False,
            'works': [{'id': '118', 'title': '缘起甜韵趣恋丛生！', 'original': 'ラブピカルポッピー！',
                       'cover': '', 'date': '', 'roles': ['声优', '声优（衣川美卯）'],
                       'ratings': {'egs': {'score': None, 'votes': 0, 'scale': 100},
                                   'vndb': {'score': None, 'votes': 0, 'scale': 10},
                                   'bangumi': {'score': None, 'votes': 0, 'scale': 10}}}],
            'links': {'egs': 'https://erogamescape.org/~ap2/ero/toukei_kaiseki/creater.php?creater=36974',
                      'vndb': 'https://vndb.org/s24678', 'bangumi': 'https://bgm.tv/person/54470'},
            'error': '',
        }
        with patch('blogs.views.get_nextmoe_person', return_value=person):
            response = self.client.get(reverse('codex'), {'mode': 'person', 'person': '30017'})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '制作人员档案 / STAFF PROFILE')
        self.assertContains(response, '葉月ひかり')
        self.assertContains(response, 'mode=game&work=118')
        self.assertContains(response, '声优（衣川美卯）')

    def test_codex_api_person_search(self):
        """制作人员搜索 API 返回候选署名。"""
        from unittest.mock import patch

        with patch('blogs.views.search_nextmoe_credit_names', return_value={
                'ok': True, 'items': [{'id': '117384', 'name': '逢花 ひとも', 'latin': ''}], 'error': ''}):
            response = self.client.get(reverse('api_codex'), {'mode': 'person', 'q': '逢花'})
        self.assertEqual(response.status_code, 200)
        data = json.loads(response.content)
        self.assertEqual(data['mode'], 'person')
        self.assertEqual(data['items'][0]['id'], '117384')

    def test_codex_tag_search_renders(self):
        """标签搜索：mode=tag&q= 展示匹配标签候选并可进入标签档案。"""
        from unittest.mock import patch

        with patch('blogs.views.search_nextmoe_tags', return_value={
                'ok': True, 'items': [{'id': '1287', 'name': '温泉', 'work_count': 20}],
                'error': ''}):
            response = self.client.get(reverse('codex'), {'mode': 'tag', 'q': '温泉'})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'mode=tag&tag=1287')
        self.assertContains(response, '温泉')

    def test_codex_api_tag_search(self):
        """标签搜索 API 返回候选标签。"""
        from unittest.mock import patch

        with patch('blogs.views.search_nextmoe_tags', return_value={
                'ok': True, 'items': [{'id': '142', 'name': '纯爱', 'work_count': 3687}],
                'error': ''}):
            response = self.client.get(reverse('api_codex'), {'mode': 'tag', 'q': '纯爱'})
        self.assertEqual(response.status_code, 200)
        data = json.loads(response.content)
        self.assertEqual(data['mode'], 'tag')
        self.assertEqual(data['items'][0]['id'], '142')

    def test_wishlist_requires_login_and_add_remove(self):
        """想玩清单：未登录不可增删，登录后加入/移除/展示正常。"""
        # 未登录拒绝
        r = self.client.post(reverse('wishlist_add'), {'work_id': '3167', 'title': '测试游戏'})
        self.assertEqual(r.status_code, 302)
        self.assertIn('/accounts/login/', r.url)
        # 登录（使用测试类已有账号，若无则新建）
        from django.contrib.auth.models import User
        user = User.objects.filter(is_superuser=True).first() or User.objects.create_superuser(
            username='wish_owner', password='Pass1234', email='w@example.com')
        self.client.force_login(user)
        # 加入
        add = self.client.post(reverse('wishlist_add'), {
            'work_id': '3167', 'title': '想和小日向柚月共度初夜！',
            'original': '小日向柚月と初夜したいっ！', 'cover': '',
            'score_egs': '72', 'score_vndb': '6.3', 'score_bgm': '6.5',
        })
        self.assertEqual(add.status_code, 200)
        self.assertTrue(json.loads(add.content)['ok'])
        self.assertEqual(json.loads(add.content)['count'], 1)
        # 重复加入不产生重复条目（刷新信息）
        self.client.post(reverse('wishlist_add'), {
            'work_id': '3167', 'title': '想和小日向柚月共度初夜！',
            'original': '小日向柚月と初夜したいっ！',
            'score_egs': '72', 'score_vndb': '6.3', 'score_bgm': '6.5',
        })
        self.assertEqual(WishGame.objects.count(), 1)
        # 展示页
        page = self.client.get(reverse('wishlist'))
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, '想和小日向柚月共度初夜！')
        self.assertContains(page, 'EGS 72')
        # 移除
        rm = self.client.post(reverse('wishlist_remove'), {'work_id': '3167'})
        self.assertTrue(json.loads(rm.content)['ok'])
        self.assertEqual(WishGame.objects.count(), 0)

    def test_music_player_import_ui_present(self):
        """音乐播放器包含导入本地音频的文件输入与按钮。"""
        response = self.client.get(reverse('index'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="music-file"')
        self.assertContains(response, '导入本地音频')
        self.assertContains(response, 'accept="audio/*"')

    def test_collections_five_status_and_rating_range(self):
        """书影游五状态板块与 0-10 小数评分校验。"""
        from decimal import Decimal
        from django.core.exceptions import ValidationError

        # 0-10 小数评分合法
        it = MediaItem.objects.create(kind='book', title='小数评分书', rating=Decimal('8.5'), status='on_hold')
        self.assertEqual(str(it.rating), '8.5')
        self.assertEqual(it.status, 'on_hold')
        # 超出范围被模型校验拒绝
        bad = MediaItem(kind='book', title='超分', rating=Decimal('10.5'))
        with self.assertRaises(ValidationError):
            bad.full_clean()
        # 五状态板块均渲染
        response = self.client.get(reverse('collections'), {'kind': 'book'})
        self.assertEqual(response.status_code, 200)
        for label in ('想看', '在看', '看过', '搁置', '抛弃'):
            self.assertContains(response, label)

    def test_collection_add_status_remove(self):
        """搜索结果加入书影游、切换板块、移出；未登录拒绝。"""
        from django.contrib.auth.models import User

        r = self.client.post(reverse('collection_add'), {'kind': 'book', 'title': '未登录'})
        self.assertEqual(r.status_code, 302)

        user = User.objects.filter(is_superuser=True).first() or User.objects.create_superuser(
            username='coll_owner', password='Pass1234', email='c@example.com')
        self.client.force_login(user)
        add = self.client.post(reverse('collection_add'), {
            'kind': 'movie', 'external_id': '1291561', 'title': '千与千寻',
            'creator': '宫崎骏', 'rating': '9.4', 'status': 'wish', 'source': 'douban',
        })
        self.assertEqual(add.status_code, 200)
        data = json.loads(add.content)
        self.assertTrue(data['ok'])
        self.assertEqual(data['status'], 'wish')
        item_id = data['id']
        # 重复加入不产生重复
        self.client.post(reverse('collection_add'), {
            'kind': 'movie', 'external_id': '1291561', 'title': '千与千寻', 'status': 'done',
        })
        self.assertEqual(MediaItem.objects.filter(kind='movie', external_id='1291561').count(), 1)
        self.assertEqual(MediaItem.objects.get(pk=item_id).status, 'done')
        # 评分越界拒绝
        bad = self.client.post(reverse('collection_add'), {
            'kind': 'movie', 'title': '越界', 'rating': '12',
        })
        self.assertEqual(bad.status_code, 400)
        # 切换板块
        st = self.client.post(reverse('collection_status'), {'id': item_id, 'status': 'on_hold'})
        self.assertTrue(json.loads(st.content)['ok'])
        self.assertEqual(MediaItem.objects.get(pk=item_id).status, 'on_hold')
        # 移出
        rm = self.client.post(reverse('collection_remove'), {'id': item_id})
        self.assertTrue(json.loads(rm.content)['ok'])
        self.assertFalse(MediaItem.objects.filter(pk=item_id).exists())

    def test_codex_douban_book_movie_modes(self):
        """豆瓣书籍 / 影视模式渲染评分与一键加入按钮。"""
        from unittest.mock import patch

        detail = {
            'ok': True, 'id': '2567698', 'kind': 'book', 'title': '三体',
            'original': '“地球往事”三部曲之一', 'creator': '刘慈欣',
            'score': 8.9, 'votes': 520222, 'intro': '文化大革命如火如荼…',
            'cover': '', 'facts': '重庆出版社 · 2008-1', 'tags': ['科幻'],
            'url': 'https://book.douban.com/subject/2567698/', 'error': '',
        }
        with patch('blogs.views.search_douban', return_value={
                'ok': True, 'items': [{'id': '2567698', 'title': '三体', 'year': '2008'}], 'error': ''}), \
             patch('blogs.views.get_douban_detail', return_value=detail):
            r = self.client.get(reverse('codex'), {'mode': 'book', 'q': '三体'})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, '豆瓣评分 8.9')
        self.assertContains(r, '刘慈欣')
        self.assertContains(r, 'data-kind="book"')
        self.assertContains(r, '/collections/add/')

    def test_codex_trait_profile_and_clickable_traits(self):
        """角色属性可点击查同属性角色，且支持属性搜索。"""
        from unittest.mock import patch

        char = {
            'ok': True, 'id': '154042', 'name': '朽木冬子', 'latin': '朽木 冬子', 'code': '',
            'image': '', 'birthday': '', 'zodiac': '', 'days_to_birthday': None, 'gender': '',
            'height': '', 'measurements': '', 'blood_type': '', 'voices': [], 'intro': '',
            'intro_machine': False, 'works': [],
            'traits': ['黑色', '傲娇'],
            'trait_items': [{'id': '2560', 'name': '黑色', 'group': '毛发'},
                            {'id': '1137', 'name': '傲娇', 'group': '性格'}],
            'links': {}, 'error': '',
        }
        with patch('blogs.views.get_nextmoe_character', return_value=char):
            r = self.client.get(reverse('codex'), {'mode': 'character', 'char': '154042'})
        self.assertContains(r, 'mode=trait&trait=2560')
        self.assertContains(r, 'mode=trait&trait=1137')

        trait_detail = {
            'ok': True, 'trait': {'id': '1137', 'name': '傲娇', 'group': '性格', 'url': ''},
            'items': [{'id': '154042', 'name': '朽木冬子', 'latin': '', 'image': '', 'code': ''}],
            'error': '',
        }
        with patch('blogs.views.search_nextmoe_traits', return_value={
                'ok': True, 'items': [{'id': '1137', 'name': '傲娇', 'group': '性格'}], 'error': ''}), \
             patch('blogs.views.get_nextmoe_trait_characters', return_value=trait_detail):
            r2 = self.client.get(reverse('codex'), {'mode': 'trait', 'q': '傲娇'})
        self.assertEqual(r2.status_code, 200)
        self.assertContains(r2, '属性档案 / TRAIT PROFILE')
        self.assertContains(r2, 'mode=character&char=154042')

    def test_music_api_and_list_page(self):
        """后台音乐曲目通过 API 输出，并在音乐列表页展示。"""
        from django.core.files.uploadedfile import SimpleUploadedFile

        MusicTrack.objects.create(
            title='测试曲目', artist='测试歌手',
            audio=SimpleUploadedFile('t.mp3', b'ID3', content_type='audio/mpeg'),
        )
        api = self.client.get(reverse('api_music'))
        self.assertEqual(api.status_code, 200)
        tracks = json.loads(api.content)['tracks']
        self.assertEqual(len(tracks), 1)
        self.assertEqual(tracks[0]['title'], '测试曲目')
        self.assertTrue(tracks[0]['url'].startswith('/media/music/'))
        self.assertNotIn('127.0.0.1', tracks[0]['url'])
        # 反向代理未透传 Host 时仍返回相对地址，公网播放器可正常加载
        proxied = self.client.get(reverse('api_music'), HTTP_HOST='127.0.0.1', secure=True)
        proxied_tracks = json.loads(proxied.content)['tracks']
        self.assertEqual(proxied_tracks[0]['url'], tracks[0]['url'])
        page = self.client.get(reverse('music_list'))
        self.assertContains(page, '测试曲目')
        self.assertContains(page, 'blogPlayUrl')

    def test_douban_cover_proxy_whitelist(self):
        """豆瓣图片 CDN 允许代理，其它域名仍拒绝。"""
        ok = self.client.get(reverse('game_cover'),
                             {'url': 'https://img3.doubanio.com/view/subject/l/public/s2768378.jpg'})
        self.assertIn(ok.status_code, (200, 502))
        bad = self.client.get(reverse('game_cover'), {'url': 'https://evil.example/x.jpg'})
        self.assertEqual(bad.status_code, 400)

    # ===== 书影游状态板块详情、板块内搜索与评分/短评修改 =====
    def test_collections_status_entry_and_detail_search(self):
        """五状态入口卡片可点击进入对应板块，板块内可按关键词搜索。"""
        user = User.objects.create_user(username='coll_viewer', password=PASSWORD)
        self.client.force_login(user)
        MediaItem.objects.create(kind='book', title='三体', creator='刘慈欣', rating=9,
                                 status='done', comment='很棒', owner=user)
        MediaItem.objects.create(kind='book', title='球状闪电', creator='刘慈欣', rating=8,
                                 status='on_hold', owner=user)
        overview = self.client.get(reverse('collections'), {'kind': 'book'})
        self.assertEqual(overview.status_code, 200)
        # 入口卡片链接到具体状态
        self.assertContains(overview, 'status=done')
        self.assertContains(overview, 'status=on_hold')
        # 详情页仅展示该状态
        done = self.client.get(reverse('collections'), {'kind': 'book', 'status': 'done'})
        self.assertContains(done, '三体')
        self.assertNotContains(done, '球状闪电')
        self.assertContains(done, 'coll-rating-input')
        self.assertContains(done, 'coll-comment-input')
        # 板块内搜索
        searched = self.client.get(reverse('collections'),
                                   {'kind': 'book', 'status': 'done', 'q': '刘慈欣'})
        self.assertContains(searched, '三体')
        missed = self.client.get(reverse('collections'),
                                 {'kind': 'book', 'status': 'done', 'q': '不存在的关键词'})
        self.assertNotContains(missed, '三体')

    def test_collection_update_rating_and_comment(self):
        """在板块内修改评分与短评；校验 0-10 与登录权限。"""
        from decimal import Decimal
        user = User.objects.create_user(username='rate_owner', password=PASSWORD)
        item = MediaItem.objects.create(kind='movie', title='千与千寻', rating=9,
                                        status='done', comment='旧短评', owner=user)
        # 未登录拒绝
        guest = self.client.post(reverse('collection_update'),
                                 {'id': item.pk, 'rating': '9.5'})
        self.assertEqual(guest.status_code, 302)
        self.client.force_login(user)
        ok = self.client.post(reverse('collection_update'),
                              {'id': item.pk, 'rating': '9.5', 'comment': '新短评'})
        self.assertEqual(ok.status_code, 200)
        data = json.loads(ok.content)
        self.assertTrue(data['ok'])
        self.assertEqual(data['rating'], '9.5')
        item.refresh_from_db()
        self.assertEqual(item.rating, Decimal('9.5'))
        self.assertEqual(item.comment, '新短评')
        # 越界评分拒绝
        bad = self.client.post(reverse('collection_update'),
                               {'id': item.pk, 'rating': '11'})
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(MediaItem.objects.get(pk=item.pk).rating, Decimal('9.5'))

    # ===== Bangumi 动漫与动漫角色资料卡 =====
    def test_codex_anime_card_renders(self):
        """Bangumi 动漫卡展示评分/票数/制作信息/角色/标签/关联作品与一键加入。"""
        from unittest.mock import patch

        anime = {
            'ok': True, 'id': '400602', 'kind': 'anime', 'title': '葬送的芙莉莲',
            'original': '葬送のフリーレン', 'cover': 'https://bgmimg.anibt.net/pic/cover/l/x.jpg',
            'score': 8.5, 'votes': 37300, 'date': '2023-09-29', 'platform': 'TV',
            'summary': '魔法使芙莉莲的旅途。',
            'tags': ['治愈', '奇幻'],
            'facts': [{'label': '动画制作', 'value': 'MADHOUSE'},
                      {'label': '导演', 'value': '斎藤圭一郎'}],
            'characters': [{'id': '86246', 'name': '芙莉莲', 'role': '主角', 'image': ''}],
            'people': [{'id': '31113', 'name': '种崎敦美', 'role': 'CV'}],
            'relations': [{'id': '515759', 'title': '葬送的芙莉莲 第二季', 'type': 2, 'relation': '续作'}],
            'url': 'https://bgm.tv/subject/400602', 'error': '',
        }
        with patch('blogs.views.search_bangumi_anime', return_value={
                'ok': True, 'items': [{'id': '400602', 'title': '葬送的芙莉莲'}], 'error': ''}), \
             patch('blogs.views.get_bangumi_anime', return_value=anime):
            r = self.client.get(reverse('codex'), {'mode': 'anime', 'q': '芙莉莲'})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, '葬送的芙莉莲')
        self.assertContains(r, 'Bangumi 评分 8.5 / 10')
        self.assertContains(r, '37300 人评分')
        self.assertContains(r, 'mode=anime_char&char=86246')
        self.assertContains(r, 'mode=anime_person&person=31113')
        self.assertContains(r, 'mode=anime&subject=515759')
        self.assertContains(r, 'wish-actions')

    def test_codex_anime_character_card_renders(self):
        """动漫角色卡展示声优、简介与所属作品（可点击查动漫）。"""
        from unittest.mock import patch

        character = {
            'ok': True, 'id': '86246', 'name': '芙莉莲', 'original': 'フリーレン',
            'image': '', 'summary': '千年以上生きるエルフ。',
            'facts': [{'label': '声优', 'value': '种崎敦美'},
                      {'label': '性别', 'value': '女'}],
            'works': [{'id': '400602', 'title': '葬送的芙莉莲', 'original': '葬送のフリーレン',
                       'cover': '', 'score': 8.5, 'date': '2023-09-29'}],
            'url': 'https://bgm.tv/character/86246', 'error': '',
        }
        with patch('blogs.views.get_bangumi_character', return_value=character):
            r = self.client.get(reverse('codex'), {'mode': 'anime_char', 'char': '86246'})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, '芙莉莲')
        self.assertContains(r, '种崎敦美')
        self.assertContains(r, 'mode=anime&subject=400602')

    def test_codex_anime_api_json(self):
        """动漫搜索 API 返回 Bangumi 结果。"""
        from unittest.mock import patch

        with patch('blogs.views.search_bangumi_anime', return_value={
                'ok': True, 'items': [{'id': '400602', 'title': '葬送的芙莉莲', 'score': 8.5}],
                'error': ''}):
            r = self.client.get(reverse('api_codex'), {'mode': 'anime', 'q': '芙莉莲'})
        self.assertEqual(r.status_code, 200)
        data = json.loads(r.content)
        self.assertEqual(data['mode'], 'anime')
        self.assertEqual(data['items'][0]['id'], '400602')

    # ===== 开发商 / 发行商可点击查公司档案 =====
    def test_codex_work_card_developer_publisher_clickable(self):
        """游戏资料卡的开发与发行商链接到公司档案。"""
        from unittest.mock import patch

        work = {
            'ok': True, 'id': '3167', 'title': '沙耶之歌', 'original': '沙耶の唄',
            'cover': '', 'code': 'v56633',
            'ratings': {'egs': {'score': 85, 'votes': 100},
                        'vndb': {'score': 8.2, 'votes': 200},
                        'bangumi': {'score': 8.1, 'votes': 300}},
            'date': '2003-12-26', 'developers': ['Nitroplus'], 'publishers': ['Nitroplus'],
            'developer_items': [{'id': '46', 'name': 'Nitroplus'}],
            'publisher_items': [{'id': '46', 'name': 'Nitroplus'}],
            'platforms': ['Windows'], 'status': '已发售', 'engines': [],
            'age_rating': 'PC 18+', 'olang': '日语', 'intro': '', 'intro_machine': False,
            'tags': [], 'tag_items': [], 'characters': [], 'staff': [], 'voices': [],
            'voice_items': [], 'version_span': '', 'length': '', 'relations': [],
            'links': {'egs': '', 'vndb': '', 'bangumi': ''}, 'error': '',
        }
        with patch('blogs.views.get_nextmoe_work', return_value=work):
            r = self.client.get(reverse('codex'), {'mode': 'game', 'work': '3167'})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'mode=company&company=46')

    def test_codex_company_profile_renders(self):
        """制作公司档案卡展示公司信息与旗下作品（点击可查游戏）。"""
        from unittest.mock import patch

        company = {
            'ok': True, 'id': '46', 'name': 'ユニゾンシフト', 'latin': '',
            'kind': 'company', 'company_kind': '发行商 / 制作公司',
            'work_count': 36, 'follower_count': 1, 'logo': '',
            'works': [{'id': '3167', 'title': '沙耶之歌', 'original': '沙耶の唄',
                       'cover': '', 'date': '2003-12-26'}],
            'error': '',
        }
        with patch('blogs.views.get_nextmoe_company', return_value=company):
            r = self.client.get(reverse('codex'), {'mode': 'company', 'company': '46'})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'ユニゾンシフト')
        self.assertContains(r, '36 部')
        self.assertContains(r, 'mode=game&work=3167')

    def test_nextmoe_company_helpers(self):
        """NextMoe 公司搜索与档案函数字段解析。"""
        from unittest.mock import patch
        from .game_api import get_nextmoe_company, search_nextmoe_companies

        with patch('blogs.game_api._nextmoe_get', side_effect=[
            {'items': [{'id': '46', 'display_name': 'ユニゾンシフト', 'work_count': 36}]},
        ]):
            s = search_nextmoe_companies('ユニゾン')
        self.assertTrue(s['ok'])
        self.assertEqual(s['items'][0]['id'], '46')
        with patch('blogs.game_api._nextmoe_get', side_effect=[
            {'id': '46', 'display_name': 'ユニゾンシフト', 'company_kind': 'publisher',
             'work_count': 36, 'follower_count': 1},
            {'items': [{'id': '3167', 'display_name': '沙耶の唄',
                        'localized': {'zh-Hans': {'value': '沙耶之歌'}},
                        'cover': {'url': 'https://x/c.webp'}, 'release_date': '2003-12-26'}]},
        ]) as mocked:
            c = get_nextmoe_company('46')
        self.assertTrue(c['ok'])
        self.assertEqual(c['name'], 'ユニゾンシフト')
        self.assertEqual(c['works'][0]['title'], '沙耶之歌')
        # 回归：按公司查作品必须用 company_id（company 参数会被 NextMoe 忽略）
        works_call = mocked.call_args_list[1]
        self.assertEqual(works_call.args[0], '/catalog/works')
        self.assertEqual(works_call.args[1].get('company_id'), '46')
        self.assertNotIn('company', works_call.args[1])


class UploadFeatureTests(TestCase):
    """头像上传与文章图片/附件上传功能测试。"""

    def setUp(self):
        import io
        import tempfile
        from PIL import Image
        from django.core.files.uploadedfile import SimpleUploadedFile
        from django.test import override_settings

        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        override = override_settings(MEDIA_ROOT=self.tmp.name, MEDIA_URL='/media/')
        override.enable()
        self.addCleanup(override.disable)

        self.SimpleUploadedFile = SimpleUploadedFile
        buf = io.BytesIO()
        Image.new('RGB', (12, 12), 'red').save(buf, format='PNG')
        self.png_content = buf.getvalue()

        self.owner = User.objects.create_superuser(
            username='upload_owner', password=PASSWORD, email='up@example.com')
        self.client.force_login(self.owner)

    def _png(self, name='avatar.png'):
        return self.SimpleUploadedFile(name, self.png_content, content_type='image/png')

    def _zip(self, name='bundle.zip'):
        return self.SimpleUploadedFile(name, b'PK\x03\x04fakezip', content_type='application/zip')

    # ===== 头像上传 =====
    def test_avatar_upload_and_display(self):
        """上传头像后首页/关于我/导航栏显示图片，回退文字头像逻辑正常。"""
        from .models import PostAttachment  # noqa: F401  确保模型已加载
        r = self.client.post(reverse('about_edit'), {
            'author_name': 'Yaegaki Erika', 'author_bio': '简介',
            'author_avatar': 'Y', 'location': '深圳', 'email': '', 'github': '',
            'avatar_image': self._png(),
        })
        self.assertEqual(r.status_code, 302)
        site = SiteSettings.get()
        self.assertTrue(site.avatar_image)
        self.assertIn('/media/avatar/', site.avatar_image.url)
        for view_name, kwargs in [('index', {}), ('about', {})]:
            html = self.client.get(reverse(view_name, **kwargs)).content.decode()
            self.assertIn('<img src="' + site.avatar_image.url + '"', html)

    def test_avatar_clear_restores_text_avatar(self):
        """勾选清除头像后恢复为文字头像。"""
        self.client.post(reverse('about_edit'), {
            'author_name': 'N', 'author_bio': 'b', 'author_avatar': 'N',
            'location': '', 'email': '', 'github': '', 'avatar_image': self._png(),
        })
        self.assertTrue(SiteSettings.get().avatar_image)
        r = self.client.post(reverse('about_edit'), {
            'author_name': 'N', 'author_bio': 'b', 'author_avatar': 'N',
            'location': '', 'email': '', 'github': '', 'clear_avatar': 'on',
        })
        self.assertEqual(r.status_code, 302)
        self.assertFalse(SiteSettings.get().avatar_image)
        self.assertContains(self.client.get(reverse('about')), 'class="avatar">N<')

    def test_avatar_rejects_oversized_image(self):
        """超过 2 MB 的头像被拒绝。"""
        big = self.SimpleUploadedFile('big.png', b'\x89PNG' + b'0' * (2 * 1024 * 1024 + 10),
                                      content_type='image/png')
        r = self.client.post(reverse('about_edit'), {
            'author_name': 'N', 'author_bio': 'b', 'author_avatar': 'N',
            'location': '', 'email': '', 'github': '', 'avatar_image': big,
        })
        self.assertEqual(r.status_code, 200)
        self.assertFalse(SiteSettings.get().avatar_image)
        self.assertContains(r, '2 MB')

    # ===== 编辑器上传与文章附件 =====
    def test_upload_asset_image_and_archive(self):
        """编辑器上传图片返回 Markdown 图片，上传压缩包返回下载链接；拦截危险类型。"""
        r = self.client.post(reverse('upload_asset'), {'file': self._png('pic.png')})
        self.assertEqual(r.status_code, 200)
        d = json.loads(r.content)
        self.assertTrue(d['ok'])
        self.assertTrue(d['is_image'])
        self.assertIn('![pic.png](/media/post_files/', d['markdown'])

        r = self.client.post(reverse('upload_asset'), {'file': self._zip('pack.zip')})
        d = json.loads(r.content)
        self.assertTrue(d['ok'])
        self.assertFalse(d['is_image'])
        self.assertIn('[pack.zip', d['markdown'])

        exe = self.SimpleUploadedFile('run.exe', b'MZ', content_type='application/octet-stream')
        r = self.client.post(reverse('upload_asset'), {'file': exe})
        self.assertEqual(r.status_code, 400)
        self.assertFalse(json.loads(r.content)['ok'])

        self.client.logout()
        r = self.client.post(reverse('upload_asset'), {'file': self._png()})
        self.assertEqual(r.status_code, 302)

    def test_new_post_with_multiple_attachments(self):
        """发布文章时上传图片 + 压缩包，正文追加引用且详情页展示附件区。"""
        from .models import PostAttachment
        r = self.client.post(reverse('new_post'), {
            'title': '带附件的文章', 'text': '正文内容',
            'attachments': [self._png('img.png'), self._zip('data.zip')],
        })
        self.assertEqual(r.status_code, 302)
        post = BlogPost.objects.get(title='带附件的文章')
        atts = list(PostAttachment.objects.filter(post=post))
        self.assertEqual(len(atts), 2)
        self.assertEqual(sum(1 for a in atts if a.is_image), 1)
        self.assertIn('![img.png](/media/post_files/', post.text)
        self.assertIn('[data.zip', post.text)
        html = self.client.get(reverse('post_detail', args=[post.pk])).content.decode()
        self.assertIn('post-attachments', html)
        self.assertIn('data.zip', html)
        self.assertIn('<img src="' + next(a.file.url for a in atts if a.is_image) + '"', html)

    def test_edit_post_add_and_delete_attachment(self):
        """编辑文章可新增附件，也可勾选删除已有附件。"""
        from .models import PostAttachment
        post = BlogPost.objects.create(title='可编辑', text='正文', owner=self.owner)
        first = PostAttachment.objects.create(
            post=post, file=self._png('a.png'), original_name='a.png', is_image=True, size=12)
        r = self.client.post(reverse('edit_post', args=[post.pk]), {
            'title': '可编辑', 'text': '正文',
            'del_attachment': [str(first.pk)],
            'attachments': [self._zip('new.zip')],
        })
        self.assertEqual(r.status_code, 302)
        self.assertFalse(PostAttachment.objects.filter(pk=first.pk).exists())
        self.assertEqual(PostAttachment.objects.filter(post=post).count(), 1)
        self.assertEqual(PostAttachment.objects.get(post=post).original_name, 'new.zip')

    def test_markdown_renders_local_media_image_and_link(self):
        """Markdown 渲染器支持 /media/ 本地图片与附件下载链接。"""
        html, _ = render_markdown('![图](/media/post_files/x.png)\n\n[包](/media/post_files/a.zip)')
        self.assertIn('<img src="/media/post_files/x.png"', html)
        self.assertIn('<a href="/media/post_files/a.zip"', html)


class InteractionAndAccountTests(TestCase):
    """评论删除、历史记录、文章收藏与账号昵称/密码管理。"""

    def setUp(self):
        self.owner = User.objects.create_user(username='owner', password=PASSWORD, is_staff=True)
        self.other = User.objects.create_user(username='other', password=PASSWORD)
        self.post = BlogPost.objects.create(title='测试文章', text='正文内容', owner=self.owner)

    def _guest_comment(self, content='游客评论'):
        r = self.client.post(reverse('post_detail', args=[self.post.pk]),
                             {'action': 'comment', 'content': content})
        self.assertEqual(r.status_code, 302)
        return Comment.objects.get(content=content)

    def test_delete_own_guest_comment(self):
        """游客可删除自己发的评论，删除后跳转回文章页。"""
        c = self._guest_comment()
        r = self.client.post(reverse('delete_comment', args=[c.pk]))
        self.assertEqual(r.status_code, 302)
        self.assertFalse(Comment.objects.filter(pk=c.pk).exists())

    def test_cannot_delete_others_comment(self):
        """不能删除他人评论（不同游客会话 / 非文章作者登录用户）。"""
        c = self._guest_comment()
        self.client.logout()  # 游客会话切换
        self.client.cookies.clear()
        r = self.client.post(reverse('delete_comment', args=[c.pk]))
        self.assertEqual(r.status_code, 403)
        self.assertTrue(Comment.objects.filter(pk=c.pk).exists())

    def test_post_owner_can_delete_any_comment(self):
        """文章作者可删除自己文章下的任意评论。"""
        c = self._guest_comment()
        self.client.login(username='owner', password=PASSWORD)
        r = self.client.post(reverse('delete_comment', args=[c.pk]))
        self.assertEqual(r.status_code, 302)
        self.assertFalse(Comment.objects.filter(pk=c.pk).exists())

    def test_logged_in_comment_owner_can_delete(self):
        """登录用户可删除自己发的评论，且删除按钮在详情页可见。"""
        self.client.login(username='other', password=PASSWORD)
        self.client.post(reverse('post_detail', args=[self.post.pk]),
                         {'action': 'comment', 'content': '登录评论'})
        c = Comment.objects.get()
        detail = self.client.get(reverse('post_detail', args=[self.post.pk]))
        self.assertContains(detail, reverse('delete_comment', args=[c.pk]))
        self.client.post(reverse('delete_comment', args=[c.pk]))
        self.assertFalse(Comment.objects.filter(pk=c.pk).exists())

    def test_delete_comment_rejects_get(self):
        c = self._guest_comment()
        self.assertEqual(self.client.get(reverse('delete_comment', args=[c.pk])).status_code, 405)

    def test_browse_like_comment_history(self):
        """浏览、点赞、评论历史均按访客标识记录并可在个人记录页查看。"""
        url = reverse('post_detail', args=[self.post.pk])
        self.client.get(url)
        self.client.post(reverse('like_post', args=[self.post.pk]))
        self._guest_comment('我评论过')

        page = self.client.get(reverse('my_history'))
        self.assertContains(page, '测试文章')
        self.assertContains(page, '浏览于')
        like_page = self.client.get(reverse('my_history'), {'tab': 'like'})
        self.assertContains(like_page, '测试文章')
        self.assertContains(like_page, '点赞于')
        comment_page = self.client.get(reverse('my_history'), {'tab': 'comment'})
        self.assertContains(comment_page, '我评论过')

        # 取消点赞后历史仍保留，并标注「已取消」
        self.client.post(reverse('like_post', args=[self.post.pk]))
        like_page = self.client.get(reverse('my_history'), {'tab': 'like'})
        self.assertContains(like_page, '已取消')

    def test_history_dedup_browse(self):
        """重复浏览同一篇文章只保留一条历史。"""
        url = reverse('post_detail', args=[self.post.pk])
        self.client.get(url)
        self.client.get(url)
        from .models import BrowseHistory
        self.assertEqual(BrowseHistory.objects.filter(post=self.post).count(), 1)

    def test_favorite_toggle_and_list(self):
        """收藏 / 取消收藏，收藏列表展示。"""
        url = reverse('toggle_favorite', args=[self.post.pk])
        r1 = self.client.post(url, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertTrue(json.loads(r1.content)['favorited'])
        fav_page = self.client.get(reverse('favorites'))
        self.assertContains(fav_page, '测试文章')
        detail = self.client.get(reverse('post_detail', args=[self.post.pk]))
        self.assertTrue(detail.context['favorited'])
        r2 = self.client.post(url, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertFalse(json.loads(r2.content)['favorited'])
        self.assertNotContains(self.client.get(reverse('favorites')), '测试文章')

    def test_register_unique_nickname_and_reuse_after_rename(self):
        """注册昵称唯一；修改昵称后旧昵称释放可被他人注册。"""
        r = self.client.post(reverse('register'), {
            'username': 'alice', 'password1': 'S3cure-pass-2026', 'password2': 'S3cure-pass-2026',
        })
        self.assertEqual(r.status_code, 302)
        self.assertTrue(User.objects.filter(username='alice').exists())
        self.client.logout()

        # 重复昵称被拒绝
        r2 = self.client.post(reverse('register'), {
            'username': 'alice', 'password1': 'S3cure-pass-2026', 'password2': 'S3cure-pass-2026',
        })
        self.assertEqual(r2.status_code, 200)
        self.assertContains(r2, '已被使用')

        # alice 登录后把昵称改为 alice_new
        self.client.login(username='alice', password='S3cure-pass-2026')
        r3 = self.client.post(reverse('account_settings'),
                              {'action': 'profile', 'username': 'alice_new'})
        self.assertEqual(r3.status_code, 302)
        self.assertFalse(User.objects.filter(username='alice').exists())
        self.assertTrue(User.objects.filter(username='alice_new').exists())
        self.client.logout()

        # 旧昵称 alice 现在可用于注册新账号
        r4 = self.client.post(reverse('register'), {
            'username': 'alice', 'password1': 'Another-pass-2026', 'password2': 'Another-pass-2026',
        })
        self.assertEqual(r4.status_code, 302)
        self.assertTrue(User.objects.filter(username='alice').exists())

    def test_change_password_keeps_login(self):
        """修改密码需原密码正确，改后保持登录状态。"""
        self.client.login(username='other', password=PASSWORD)
        wrong = self.client.post(reverse('account_settings'), {
            'action': 'password', 'old_password': 'bad',
            'new_password1': 'New-pass-2026!', 'new_password2': 'New-pass-2026!',
        })
        self.assertEqual(wrong.status_code, 200)
        ok = self.client.post(reverse('account_settings'), {
            'action': 'password', 'old_password': PASSWORD,
            'new_password1': 'New-pass-2026!', 'new_password2': 'New-pass-2026!',
        })
        self.assertEqual(ok.status_code, 302)
        self.client.logout()
        self.assertFalse(self.client.login(username='other', password=PASSWORD))
        self.assertTrue(self.client.login(username='other', password='New-pass-2026!'))

    def test_nickname_unique_case_insensitive(self):
        """昵称校验不区分大小写，且不允许占用他人昵称。"""
        self.client.login(username='other', password=PASSWORD)
        r = self.client.post(reverse('account_settings'),
                             {'action': 'profile', 'username': 'OWNER'})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, '已被使用')


class CompactCardAndFlexiblePostTests(TestCase):
    """首页卡片精简展示、标题/封面可选、分类多选与现场创建。"""

    def setUp(self):
        self.owner = User.objects.create_user(username='writer', password=PASSWORD, is_staff=True)
        self.c1 = Category.objects.create(name='随笔')
        self.c2 = Category.objects.create(name='技术')
        self.client.login(username='writer', password=PASSWORD)

    def test_index_card_shows_cover_title_two_line_summary_not_full_text(self):
        """首页卡片显示封面、标题与两行摘要，不渲染全文。"""
        post = BlogPost.objects.create(
            title='卡片标题', text='第一段摘要内容。' + '很长很长的正文内容。' * 40,
            owner=self.owner,
        )
        post.categories.add(self.c1)
        resp = self.client.get(reverse('index'))
        self.assertContains(resp, '卡片标题')
        self.assertContains(resp, 'post-summary')
        self.assertContains(resp, 'post-card-compact')
        # 摘要截断，不出现全文结尾
        self.assertNotContains(resp, '很长很长的正文内容。' * 40)

    def test_title_and_cover_are_optional(self):
        """标题与封面均可留空发布，卡片回退显示正文摘要。"""
        r = self.client.post(reverse('new_post'), {
            'title': '', 'text': '这是一篇没有标题的文章正文。',
        })
        self.assertEqual(r.status_code, 302)
        post = BlogPost.objects.get()
        self.assertEqual(post.title, '')
        self.assertFalse(post.cover)
        self.assertIn('没有标题', post.display_title())
        resp = self.client.get(reverse('index'))
        self.assertContains(resp, '这是一篇没有标题的文章正文')

    def test_cover_upload_on_create_and_edit(self):
        """发布和编辑时可上传封面图片并展示在卡片上。"""
        from django.core.files.uploadedfile import SimpleUploadedFile
        # 最小的合法 PNG（1x1 透明）
        png = (b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01'
               b'\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\nIDATx\x9cc\x00\x01'
               b'\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82')
        upload = SimpleUploadedFile('cover.png', png, content_type='image/png')
        r = self.client.post(reverse('new_post'), {
            'title': '有封面的文章', 'text': '正文', 'cover': upload,
        })
        self.assertEqual(r.status_code, 302)
        post = BlogPost.objects.get(title='有封面的文章')
        self.assertTrue(post.cover)
        self.assertTrue(post.cover.name.startswith('post_covers/'))
        detail = self.client.get(reverse('post_detail', args=[post.pk]))
        self.assertContains(detail, post.cover.url)
        index = self.client.get(reverse('index'))
        self.assertContains(index, 'class="post-cover"')

    def test_categories_multi_select_and_create_new(self):
        """分类可多选，并可在写文章时现场创建新分类；表单不含标签。"""
        new_page = self.client.get(reverse('new_post'))
        self.assertNotContains(new_page, 'id_new_tags')
        self.assertNotContains(new_page, '标签（可多选）')
        r = self.client.post(reverse('new_post'), {
            'title': '多选与新建', 'text': '正文',
            'categories': [str(self.c1.pk), str(self.c2.pk)],
            'new_categories': '游戏考据, 读书笔记',
        })
        self.assertEqual(r.status_code, 302)
        post = BlogPost.objects.get(title='多选与新建')
        self.assertEqual(set(post.categories.values_list('name', flat=True)),
                         {'随笔', '技术', '游戏考据', '读书笔记'})
        # 两个新分类都能在首页筛选
        for cat in Category.objects.filter(name__in=['游戏考据', '读书笔记']):
            filtered = self.client.get(reverse('index'), {'category': cat.slug})
            self.assertIn(post, filtered.context['posts'])

    def test_edit_can_add_new_categories(self):
        """编辑文章时也能追加新分类，且已选分类与弹出条渲染。"""
        post = BlogPost.objects.create(title='待编辑', text='正文', owner=self.owner)
        post.categories.add(self.c1)
        edit_page = self.client.get(reverse('edit_post', args=[post.pk]))
        self.assertContains(edit_page, 'category-checkbox-list')
        self.assertContains(edit_page, 'selected-categories')
        r = self.client.post(reverse('edit_post', args=[post.pk]), {
            'title': '待编辑', 'text': '正文',
            'categories': [str(self.c1.pk)],
            'new_categories': '新分类甲',
        })
        self.assertEqual(r.status_code, 302)
        self.assertEqual(set(post.categories.values_list('name', flat=True)),
                         {'随笔', '新分类甲'})

    def test_api_posts_exposes_categories_and_cover(self):
        """API 输出多分类与封面字段。"""
        post = BlogPost.objects.create(title='API 文章', text='正文', owner=self.owner)
        post.categories.add(self.c1, self.c2)
        data = json.loads(self.client.get(reverse('api_posts')).content)
        item = data['posts'][0]
        self.assertEqual(set(item['categories']), {'随笔', '技术'})
        self.assertIn('cover', item)
        self.assertIsNone(item['cover'])


class DraftAndPasteImageTests(TestCase):
    """草稿保存/草稿箱/发布/删除，以及粘贴图片上传接口。"""

    def setUp(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        self.SimpleUploadedFile = SimpleUploadedFile
        self.owner = User.objects.create_user(username='drafter', password=PASSWORD, is_staff=True)
        self.other = User.objects.create_user(username='reader', password=PASSWORD)
        self.png = (b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01'
                    b'\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\nIDATx\x9cc\x00\x01'
                    b'\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82')
        self.client.login(username='drafter', password=PASSWORD)

    def test_save_draft_hidden_until_published(self):
        """保存草稿不对外公开，草稿箱可见，发布后出现在首页与详情。"""
        r = self.client.post(reverse('new_post'), {
            'title': '未完成草稿', 'text': '只写了一半', 'action': 'draft',
        })
        self.assertEqual(r.status_code, 302)
        self.assertEqual(r.url, reverse('drafts'))
        post = BlogPost.objects.get(title='未完成草稿')
        self.assertTrue(post.is_draft)
        # 首页、详情与 API 均不展示草稿
        self.assertNotContains(self.client.get(reverse('index')), '未完成草稿')
        self.assertEqual(self.client.get(reverse('post_detail', args=[post.pk])).status_code, 404)
        data = json.loads(self.client.get(reverse('api_posts')).content)
        self.assertNotIn(post.pk, [p['id'] for p in data['posts']])
        # 草稿箱可见
        self.assertContains(self.client.get(reverse('drafts')), '未完成草稿')
        # 一键发布
        r = self.client.post(reverse('publish_draft', args=[post.pk]))
        self.assertEqual(r.status_code, 302)
        post.refresh_from_db()
        self.assertFalse(post.is_draft)
        self.assertContains(self.client.get(reverse('index')), '未完成草稿')

    def test_drafts_only_visible_to_owner(self):
        """草稿箱只列当前登录用户自己的草稿。"""
        BlogPost.objects.create(title='我的草稿', text='x', owner=self.owner, is_draft=True)
        BlogPost.objects.create(title='别人的草稿', text='x', owner=self.other, is_draft=True)
        self.client.logout()
        self.assertEqual(self.client.get(reverse('drafts')).status_code, 302)
        self.client.login(username='drafter', password=PASSWORD)
        page = self.client.get(reverse('drafts'))
        self.assertContains(page, '我的草稿')
        self.assertNotContains(page, '别人的草稿')

    def test_delete_draft(self):
        """删除草稿后从草稿箱移除，且不能删除已发布文章。"""
        post = BlogPost.objects.create(title='待删草稿', text='x', owner=self.owner, is_draft=True)
        r = self.client.post(reverse('delete_draft', args=[post.pk]))
        self.assertEqual(r.status_code, 302)
        self.assertFalse(BlogPost.objects.filter(pk=post.pk).exists())
        published = BlogPost.objects.create(title='已发布', text='x', owner=self.owner)
        self.assertEqual(self.client.post(reverse('delete_draft', args=[published.pk])).status_code, 404)
        self.assertTrue(BlogPost.objects.filter(pk=published.pk).exists())

    def test_edit_post_can_switch_between_draft_and_published(self):
        """编辑页可在「存为草稿」与「发布」间切换。"""
        post = BlogPost.objects.create(title='切换测试', text='v1', owner=self.owner)
        r = self.client.post(reverse('edit_post', args=[post.pk]), {
            'title': '切换测试', 'text': 'v2', 'action': 'draft',
        })
        self.assertEqual(r.status_code, 302)
        post.refresh_from_db()
        self.assertTrue(post.is_draft)
        self.assertEqual(post.text, 'v2')
        r = self.client.post(reverse('edit_post', args=[post.pk]), {
            'title': '切换测试', 'text': 'v3', 'action': 'publish',
        })
        self.assertEqual(r.status_code, 302)
        post.refresh_from_db()
        self.assertFalse(post.is_draft)
        self.assertEqual(post.text, 'v3')

    def test_encrypted_draft_allows_empty_password_until_publish(self):
        """加密草稿允许暂不设密码，正式发布时要求密码。"""
        r = self.client.post(reverse('new_post'), {
            'title': '加密草稿', 'text': '秘密', 'is_encrypted': 'on', 'action': 'draft',
        })
        self.assertEqual(r.status_code, 302)
        post = BlogPost.objects.get(title='加密草稿')
        self.assertTrue(post.is_draft and post.is_encrypted)
        self.assertEqual(self.client.post(reverse('publish_draft', args=[post.pk])).status_code, 302)
        post.refresh_from_db()
        self.assertTrue(post.is_draft)  # 未设密码，未发布，跳回编辑页
        r = self.client.post(reverse('publish_draft', args=[post.pk]), {'plain_password': 'secret'})
        self.assertEqual(r.status_code, 302)
        post.refresh_from_db()
        self.assertFalse(post.is_draft)
        self.assertTrue(post.check_password('secret'))

    def test_paste_image_upload_returns_markdown(self):
        """粘贴图片走 upload_asset 接口并生成 Markdown 图片语法。"""
        upload = self.SimpleUploadedFile('pasted-123.png', self.png, content_type='image/png')
        r = self.client.post(reverse('upload_asset'), {'file': upload})
        self.assertEqual(r.status_code, 200)
        d = json.loads(r.content)
        self.assertTrue(d['ok'] and d['is_image'])
        self.assertRegex(d['markdown'], r'^!\[.*\]\(/media/post_files/.*\.png\)$')


class PerUserIsolationTests(TestCase):
    """多用户数据隔离：书影游评分/清单、想玩清单、文章收藏与文章编辑。"""

    def setUp(self):
        self.alice = User.objects.create_user(username='alice', password=PASSWORD)
        self.bob = User.objects.create_user(username='bob', password=PASSWORD)
        self.alice_item = MediaItem.objects.create(
            kind='game', external_id='3167', title='爱丽丝的游戏',
            rating=Decimal('9.2'), status='done', comment='爱丽丝的短评', owner=self.alice,
        )
        self.bob_item = MediaItem.objects.create(
            kind='game', external_id='9999', title='鲍勃的游戏',
            rating=Decimal('5.0'), status='wish', owner=self.bob,
        )
        WishGame.objects.create(work_id='3167', title='爱丽丝想玩', owner=self.alice)

    def test_collections_and_counts_are_per_user(self):
        """书影游页面与侧边栏计数只显示当前用户自己的条目。"""
        self.client.force_login(self.alice)
        page = self.client.get(reverse('collections'), {'kind': 'game'})
        self.assertContains(page, '爱丽丝的游戏')
        self.assertNotContains(page, '鲍勃的游戏')
        self.assertEqual(page.context['counts']['game'], 1)
        self.client.force_login(self.bob)
        page = self.client.get(reverse('collections'), {'kind': 'game'})
        self.assertContains(page, '鲍勃的游戏')
        self.assertNotContains(page, '爱丽丝的游戏')
        self.assertEqual(page.context['counts']['game'], 1)
        # 未登录看不到任何人的私人清单
        self.client.logout()
        guest = self.client.get(reverse('collections'), {'kind': 'game'})
        self.assertNotContains(guest, '爱丽丝的游戏')
        self.assertNotContains(guest, '鲍勃的游戏')

    def test_cannot_modify_or_delete_other_users_media_item(self):
        """评分、短评、状态与移除均只能操作自己的条目。"""
        self.client.force_login(self.bob)
        for url in ('collection_update', 'collection_status', 'collection_remove'):
            r = self.client.post(reverse(url), {'id': self.alice_item.pk, 'status': 'wish', 'rating': '1.0'})
            self.assertEqual(r.status_code, 404, url)
        self.alice_item.refresh_from_db()
        self.assertEqual(self.alice_item.rating, Decimal('9.2'))
        self.assertEqual(self.alice_item.comment, '爱丽丝的短评')
        self.assertEqual(self.alice_item.status, 'done')
        # 同一 external_id 在各自账号下独立存在
        r = self.client.post(reverse('collection_add'), {
            'kind': 'game', 'external_id': '3167', 'title': '鲍勃自己的同名游戏',
            'rating': '7.5', 'status': 'wish',
        })
        self.assertEqual(r.status_code, 200)
        self.assertEqual(MediaItem.objects.filter(kind='game', external_id='3167').count(), 2)

    def test_wishlist_is_per_user(self):
        """想玩清单互不可见，同一作品可各自加入，移除只影响自己。"""
        self.client.force_login(self.bob)
        r = self.client.post(reverse('wishlist_add'), {'work_id': '3167', 'title': '鲍勃想玩'})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(json.loads(r.content)['count'], 1)
        page = self.client.get(reverse('wishlist'))
        self.assertContains(page, '鲍勃想玩')
        self.assertNotContains(page, '爱丽丝想玩')
        self.client.post(reverse('wishlist_remove'), {'work_id': '3167'})
        self.assertEqual(WishGame.objects.filter(work_id='3167').count(), 1)
        self.assertTrue(WishGame.objects.filter(work_id='3167', owner=self.alice).exists())

    def test_article_favorite_and_edit_are_per_user(self):
        """文章收藏与文章编辑按账号隔离（回归确认）。"""
        post = BlogPost.objects.create(title='爱丽丝的文章', text='正文', owner=self.alice)
        self.client.force_login(self.alice)
        self.client.post(reverse('toggle_favorite', args=[post.pk]))
        self.assertEqual(self.client.get(reverse('favorites')).status_code, 200)
        self.assertContains(self.client.get(reverse('favorites')), '爱丽丝的文章')
        self.assertContains(self.client.get(reverse('edit_post', args=[post.pk])), '爱丽丝的文章')
        # 鲍勃看不到爱丽丝的收藏，也不能编辑她的文章
        self.client.force_login(self.bob)
        self.assertNotContains(self.client.get(reverse('favorites')), '爱丽丝的文章')
        self.assertEqual(self.client.get(reverse('edit_post', args=[post.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse('edit_post', args=[post.pk]),
                                          {'title': '篡改', 'text': 'x'}).status_code, 403)
        post.refresh_from_db()
        self.assertEqual(post.title, '爱丽丝的文章')


# 1x1 透明 PNG，用于头像上传测试
TINY_PNG = (
    b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01'
    b'\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\nIDATx\x9cc\x00'
    b'\x01\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82'
)


class AvatarAndNotificationTests(TestCase):
    """文章/评论头像显示，以及点赞、评论、回复消息提醒。"""

    def setUp(self):
        self.alice = User.objects.create_user(username='alice', password=PASSWORD)
        self.bob = User.objects.create_user(username='bob', password=PASSWORD)
        self.post = BlogPost.objects.create(title='头像与通知', text='正文内容', owner=self.alice)

    def _upload_avatar(self, user, filename='me.png'):
        self.client.force_login(user)
        upload = SimpleUploadedFile(filename, TINY_PNG, content_type='image/png')
        return self.client.post(reverse('account_settings'), {
            'action': 'avatar', 'avatar': upload,
        })

    def test_user_avatar_uploaded_in_settings_shows_on_post_and_comments(self):
        """用户在账号设置上传头像后，首页文章卡片、详情页与评论都显示该头像。"""
        r = self._upload_avatar(self.bob)
        self.assertEqual(r.status_code, 302)
        profile = UserProfile.objects.get(user=self.bob)
        self.assertTrue(profile.avatar.name)
        url = profile.avatar.url

        bob_post = BlogPost.objects.create(title='鲍勃的文章', text='正文', owner=self.bob)
        Comment.objects.create(post=bob_post, author='bob', content='一条评论',
                               author_key=f'u:{self.bob.pk}')
        home = self.client.get(reverse('index'))
        self.assertContains(home, url)
        detail = self.client.get(reverse('post_detail', args=[bob_post.pk]))
        self.assertContains(detail, url)
        # 文章作者、评论者与发表身份处都出现头像图片
        self.assertGreaterEqual(detail.content.decode().count(url), 3)

    def test_guest_comment_shows_guest_text_avatar(self):
        """游客评论显示「游」字默认头像，不会报错。"""
        self.client.post(reverse('post_detail', args=[self.post.pk]), {
            'action': 'comment', 'content': '游客留言',
        })
        detail = self.client.get(reverse('post_detail', args=[self.post.pk]))
        self.assertContains(detail, 'user-avatar')
        self.assertContains(detail, '>游<')

    def test_site_owner_falls_back_to_site_avatar(self):
        """站主未单独上传头像时回退显示站点头像。"""
        site = SiteSettings.get()
        site.avatar_image = 'avatar/site.png'
        site.save(update_fields=['avatar_image'])
        self.alice.is_staff = True
        self.alice.save(update_fields=['is_staff'])
        detail = self.client.get(reverse('post_detail', args=[self.post.pk]))
        self.assertContains(detail, '/media/avatar/site.png')

    def test_new_comment_notifies_post_owner_and_badge_clears_on_read(self):
        """新评论给文章作者发提醒，小红点计数正确，打开消息中心后标为已读。"""
        self.client.force_login(self.bob)
        self.client.post(reverse('post_detail', args=[self.post.pk]), {
            'action': 'comment', 'content': '很棒的文章！',
        })
        n = Notification.objects.get(recipient=self.alice, kind='comment')
        self.assertEqual(n.actor, 'bob')
        self.assertEqual(n.comment.content, '很棒的文章！')
        self.assertIn('#comment-', n.target_url)

        self.client.force_login(self.alice)
        self.assertEqual(json.loads(self.client.get(reverse('api_notifications')).content)['unread'], 1)
        page = self.client.get(reverse('notifications'))
        self.assertContains(page, '很棒的文章！')
        self.assertContains(page, '新点赞')
        self.assertEqual(json.loads(self.client.get(reverse('api_notifications')).content)['unread'], 0)
        self.assertTrue(Notification.objects.filter(recipient=self.alice, is_read=True).exists())

    def test_reply_notifies_parent_comment_author(self):
        """回复注册用户时通知被回复者，而不是发到文章作者名下。"""
        parent = Comment.objects.create(post=self.post, author='bob', content='原帖评论',
                                        author_key=f'u:{self.bob.pk}')
        self.client.force_login(self.alice)
        self.client.post(reverse('post_detail', args=[self.post.pk]), {
            'action': 'comment', 'content': '回复你～', 'parent_id': str(parent.pk),
        })
        n = Notification.objects.get(recipient=self.bob, kind='reply')
        self.assertEqual(n.actor, 'alice')
        self.assertEqual(n.reply_to, 'bob')
        self.assertFalse(Notification.objects.filter(recipient=self.alice).exists())

    def test_reply_to_guest_comment_notifies_post_owner(self):
        """回复游客评论时通知文章作者，避免游客无账号收不到提醒。"""
        parent = Comment.objects.create(post=self.post, author='游客1234', content='游客评论',
                                        author_key='g:token')
        self.client.force_login(self.bob)
        self.client.post(reverse('post_detail', args=[self.post.pk]), {
            'action': 'comment', 'content': '回复游客', 'parent_id': str(parent.pk),
        })
        n = Notification.objects.get(recipient=self.alice, kind='reply')
        self.assertEqual(n.reply_to, '游客1234')

    def test_post_and_comment_likes_create_notifications_without_spam(self):
        """文章点赞与评论点赞产生提醒；取消点赞不提醒，重复点赞不刷屏，自己点赞不提醒。"""
        carol = User.objects.create_user(username='carol', password=PASSWORD)
        comment = Comment.objects.create(post=self.post, author='carol', content='评论内容',
                                         author_key=f'u:{carol.pk}')
        # 自己点赞自己的文章不提醒
        self.client.force_login(self.alice)
        self.client.post(reverse('like_post', args=[self.post.pk]))
        self.assertFalse(Notification.objects.exists())

        # 鲍勃点赞爱丽丝的文章、点赞卡罗尔的评论
        self.client.force_login(self.bob)
        like_url = reverse('like_post', args=[self.post.pk])
        self.assertEqual(json.loads(self.client.post(like_url).content)['liked'], True)
        self.assertEqual(json.loads(self.client.post(reverse('like_comment', args=[comment.pk])).content)['liked'], True)
        self.assertEqual(Notification.objects.filter(recipient=self.alice, kind='post_like').count(), 1)
        self.assertEqual(Notification.objects.filter(recipient=carol, kind='comment_like').count(), 1)

        # 取消再点赞不会产生重复提醒
        self.client.post(like_url)
        self.assertEqual(Notification.objects.filter(recipient=self.alice, kind='post_like').count(), 1)
        self.assertEqual(json.loads(self.client.post(like_url).content)['liked'], True)
        self.assertEqual(Notification.objects.filter(recipient=self.alice, kind='post_like').count(), 1)

        # 点赞通知按分类筛选可见
        like_page = self.client.get(reverse('notifications'), {'tab': 'like'})
        self.assertEqual(like_page.status_code, 200)
        self.assertEqual(len(like_page.context['notifications']), 0)  # bob 自己没有收到点赞

    def test_guest_like_notifies_registered_author(self):
        """游客点赞不报错，并提醒注册作者。"""
        self.client.post(reverse('like_post', args=[self.post.pk]))
        n = Notification.objects.get(recipient=self.alice, kind='post_like')
        self.assertTrue(n.actor.startswith('游客'))

    def test_notifications_requires_login(self):
        """未登录用户不能直接打开消息中心。"""
        r = self.client.get(reverse('notifications'))
        self.assertEqual(r.status_code, 302)
        self.assertIn(reverse('login'), r.url)
        self.assertEqual(json.loads(self.client.get(reverse('api_notifications')).content)['unread'], 0)


class UserProfilePageTests(TestCase):
    """用户个人主页：查看该用户文章与书影游评价，以及公开/私密设置。"""

    def setUp(self):
        self.alice = User.objects.create_user(username='alice', password=PASSWORD)
        self.bob = User.objects.create_user(username='bob', password=PASSWORD)
        self.post = BlogPost.objects.create(title='爱丽丝的公开文章', text='正文', owner=self.alice)
        self.draft = BlogPost.objects.create(
            title='爱丽丝的草稿', text='草稿正文', owner=self.alice, is_draft=True,
        )
        self.rated = MediaItem.objects.create(
            owner=self.alice, kind='game', title='星之梦', rating=Decimal('9.5'),
            comment='非常温柔的作品', status='done',
        )
        self.unrated = MediaItem.objects.create(
            owner=self.alice, kind='book', title='未评价的书', status='wish',
        )

    def test_profile_shows_posts_and_rated_items_but_not_drafts(self):
        url = reverse('user_profile', args=['alice'])
        base = self.client.get(url)
        self.assertEqual(base.status_code, 200)
        # 默认展示两个可点击板块入口，不直接展开内容
        self.assertContains(base, '发布的文章')
        self.assertContains(base, '对书影游的评价')
        self.assertNotContains(base, '爱丽丝的公开文章')
        self.assertNotContains(base, '星之梦')

        posts = self.client.get(url, {'tab': 'posts'})
        self.assertContains(posts, '爱丽丝的公开文章')
        self.assertNotContains(posts, '爱丽丝的草稿')

        reviews = self.client.get(url, {'tab': 'reviews', 'kind': 'game'})
        self.assertContains(reviews, '星之梦')
        self.assertContains(reviews, '9.5')
        self.assertContains(reviews, '非常温柔的作品')
        self.assertNotContains(reviews, '未评价的书')

    def test_profile_reviews_split_into_book_movie_game_tabs(self):
        book = MediaItem.objects.create(
            owner=self.alice, kind='book', title='书之评分', rating=Decimal('8.0'),
            comment='好看', status='done',
        )
        movie = MediaItem.objects.create(
            owner=self.alice, kind='movie', title='影之评分', rating=Decimal('7.0'),
            comment='不错', status='done',
        )
        url = reverse('user_profile', args=['alice'])
        reviews = self.client.get(url, {'tab': 'reviews'})
        # 三个子板块入口都可见，默认展示书籍
        for label in ('书籍', '影视', '游戏'):
            self.assertContains(reviews, label)
        self.assertEqual(reviews.context['kind'], 'book')
        self.assertEqual(reviews.context['counts'], {
            'posts': 1, 'book': 1, 'movie': 1, 'game': 1, 'reviews': 3,
            'followers': 0, 'following': 0,
        })
        self.assertContains(reviews, '书之评分')
        self.assertNotContains(reviews, '影之评分')
        self.assertNotContains(reviews, '星之梦')

        movie_page = self.client.get(url, {'tab': 'reviews', 'kind': 'movie'})
        self.assertContains(movie_page, '影之评分')
        self.assertNotContains(movie_page, '书之评分')
        self.assertNotContains(movie_page, '星之梦')

        game_page = self.client.get(url, {'tab': 'reviews', 'kind': 'game'})
        self.assertContains(game_page, '星之梦')
        self.assertNotContains(game_page, '影之评分')
        self.assertNotContains(game_page, '书之评分')
        # 无效参数安全回退
        fallback = self.client.get(url, {'tab': 'unknown', 'kind': 'unknown'})
        self.assertEqual(fallback.context['tab'], '')
        self.assertEqual(fallback.context['kind'], 'book')

    def test_avatar_and_nickname_link_to_profile(self):
        home = self.client.get(reverse('index'))
        self.assertContains(home, f'href="{reverse("user_profile", args=["alice"])}"')
        detail = self.client.get(reverse('post_detail', args=[self.post.pk]))
        self.assertContains(detail, f'href="{reverse("user_profile", args=["alice"])}"')
        # 游客评论不生成个人主页链接
        self.client.post(reverse('post_detail', args=[self.post.pk]), {
            'action': 'comment', 'content': '游客评论',
        })
        detail = self.client.get(reverse('post_detail', args=[self.post.pk]))
        self.assertLess(detail.content.decode().count('user-avatar-link'), 3)

    def test_privacy_settings_hide_lists_from_others_but_owner_sees_own(self):
        profile, _ = UserProfile.objects.get_or_create(user=self.alice)
        profile.show_posts = False
        profile.show_collections = False
        profile.save(update_fields=['show_posts', 'show_collections'])

        url = reverse('user_profile', args=['alice'])
        other_posts = self.client.get(url, {'tab': 'posts'})
        self.assertContains(other_posts, '设为私密')
        self.assertNotContains(other_posts, '爱丽丝的公开文章')
        other_reviews = self.client.get(url, {'tab': 'reviews', 'kind': 'game'})
        self.assertContains(other_reviews, '设为私密')
        self.assertNotContains(other_reviews, '星之梦')
        self.assertEqual(other_reviews.context['counts']['game'], 0)

        self.client.force_login(self.alice)
        own_posts = self.client.get(url, {'tab': 'posts'})
        self.assertContains(own_posts, '爱丽丝的公开文章')
        own_reviews = self.client.get(url, {'tab': 'reviews', 'kind': 'game'})
        self.assertContains(own_reviews, '星之梦')

    def test_privacy_settings_can_be_toggled_in_account_settings(self):
        self.client.force_login(self.alice)
        r = self.client.post(reverse('account_settings'), {
            'action': 'privacy', 'show_posts': '', 'show_collections': 'on',
            'show_following': 'on', 'show_followers': 'on',
        })
        self.assertEqual(r.status_code, 302)
        profile = UserProfile.objects.get(user=self.alice)
        self.assertFalse(profile.show_posts)
        self.assertTrue(profile.show_collections)
        # 仅文章列表隐藏，书影游评价仍公开（ owner 自己始终可见，故换其他用户查看）
        self.client.force_login(self.bob)
        url = reverse('user_profile', args=['alice'])
        page = self.client.get(url, {'tab': 'posts'})
        self.assertNotContains(page, '爱丽丝的公开文章')
        page = self.client.get(url, {'tab': 'reviews', 'kind': 'game'})
        self.assertContains(page, '星之梦')

    def test_unknown_user_profile_returns_404(self):
        self.assertEqual(self.client.get(reverse('user_profile', args=['nobody'])).status_code, 404)


class SiteOwnerAndFollowTests(TestCase):
    """站主删除权限与用户关注 / 关注发文提醒。"""

    def setUp(self):
        self.owner = User.objects.create_user(username='siteowner', password=PASSWORD, is_staff=True)
        self.alice = User.objects.create_user(username='alice', password=PASSWORD)
        self.bob = User.objects.create_user(username='bob', password=PASSWORD)
        self.post = BlogPost.objects.create(title='爱丽丝的文章', text='正文', owner=self.alice)
        self.comment = Comment.objects.create(
            post=self.post, author='alice', content='爱丽丝的评论',
            author_key=f'u:{self.alice.pk}',
        )

    def test_site_owner_can_delete_other_users_posts_and_comments(self):
        self.client.force_login(self.owner)
        detail = self.client.get(reverse('post_detail', args=[self.post.pk]))
        self.assertContains(detail, '删除文章')
        self.assertIn(self.comment.pk, detail.context['deletable_comment_ids'])
        home = self.client.get(reverse('index'))
        self.assertIn(self.post.pk, home.context['deletable_post_ids'])

        r = self.client.post(reverse('delete_comment', args=[self.comment.pk]))
        self.assertEqual(r.status_code, 302)
        self.assertFalse(Comment.objects.filter(pk=self.comment.pk).exists())

        r = self.client.post(reverse('delete_post', args=[self.post.pk]))
        self.assertEqual(r.status_code, 302)
        self.assertFalse(BlogPost.objects.filter(pk=self.post.pk).exists())

    def test_regular_user_cannot_delete_others_posts_or_comments(self):
        self.client.force_login(self.bob)
        self.assertEqual(self.client.post(reverse('delete_post', args=[self.post.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse('delete_comment', args=[self.comment.pk])).status_code, 403)
        self.assertTrue(BlogPost.objects.filter(pk=self.post.pk).exists())
        self.assertTrue(Comment.objects.filter(pk=self.comment.pk).exists())
        # 但文章作者本人可以删除自己文章下的评论
        self.client.force_login(self.alice)
        self.assertEqual(self.client.post(reverse('delete_comment', args=[self.comment.pk])).status_code, 302)
        self.assertFalse(Comment.objects.filter(pk=self.comment.pk).exists())

    def test_author_can_delete_own_post(self):
        self.client.force_login(self.alice)
        r = self.client.post(reverse('delete_post', args=[self.post.pk]))
        self.assertEqual(r.status_code, 302)
        self.assertFalse(BlogPost.objects.filter(pk=self.post.pk).exists())

    def test_follow_unfollow_and_profile_following_list(self):
        url = reverse('toggle_follow', args=['alice'])
        self.assertEqual(self.client.post(url).status_code, 302)  # 未登录跳转
        self.assertFalse(UserFollow.objects.exists())

        self.client.force_login(self.bob)
        self.assertEqual(self.client.post(reverse('toggle_follow', args=['bob'])).status_code, 302)
        self.assertFalse(UserFollow.objects.exists())  # 不能关注自己

        r = self.client.post(url)
        self.assertEqual(r.status_code, 302)
        self.assertTrue(UserFollow.objects.filter(follower=self.bob, followed=self.alice).exists())
        page = self.client.get(reverse('user_profile', args=['bob']), {'tab': 'following'})
        self.assertContains(page, '关注列表')
        self.assertEqual(page.context['counts']['following'], 1)
        self.assertEqual(page.context['counts']['followers'], 0)

        alice_page = self.client.get(reverse('user_profile', args=['alice']))
        self.assertTrue(alice_page.context['is_following'])
        self.assertContains(alice_page, '已关注')
        self.assertEqual(self.client.get(reverse('user_profile', args=['alice'])).context['counts']['followers'], 1)

        self.client.post(url)
        self.assertFalse(UserFollow.objects.exists())

    def test_followed_user_new_post_notifies_follower(self):
        self.client.force_login(self.bob)
        self.client.post(reverse('toggle_follow', args=['alice']))
        self.assertEqual(json.loads(self.client.get(reverse('api_notifications')).content)['unread'], 0)

        # 爱丽丝发草稿不提醒，正式发布后才提醒
        self.client.force_login(self.alice)
        self.client.post(reverse('new_post'), {
            'title': '关注者会看到的新文章', 'text': '正文内容', 'action': 'draft',
        })
        self.assertFalse(Notification.objects.filter(kind='new_post').exists())

        draft = BlogPost.objects.get(is_draft=True, owner=self.alice)
        self.client.post(reverse('publish_draft', args=[draft.pk]))
        n = Notification.objects.get(recipient=self.bob, kind='new_post')
        self.assertEqual(n.actor, 'alice')
        self.assertEqual(n.actor_key, f'u:{self.alice.pk}')
        self.assertEqual(n.post_id, draft.pk)
        self.assertIn('发布了新文章', n.description)

        self.client.force_login(self.bob)
        self.assertEqual(json.loads(self.client.get(reverse('api_notifications')).content)['unread'], 1)
        page = self.client.get(reverse('notifications'))
        self.assertContains(page, '关注者会看到的新文章')
        self.assertContains(page, '关注发文')
        follow_page = self.client.get(reverse('notifications'), {'tab': 'follow'})
        self.assertEqual(len(follow_page.context['notifications']), 1)
        self.assertEqual(json.loads(self.client.get(reverse('api_notifications')).content)['unread'], 0)

    def test_followed_user_new_post_direct_publish_notifies_all_followers(self):
        UserFollow.objects.create(follower=self.bob, followed=self.alice)
        UserFollow.objects.create(follower=self.owner, followed=self.alice)
        self.client.force_login(self.alice)
        r = self.client.post(reverse('new_post'), {
            'title': '直接发布的新文章', 'text': '正文',
        })
        self.assertEqual(r.status_code, 302)
        self.assertEqual(Notification.objects.filter(kind='new_post').count(), 2)
        self.assertFalse(Notification.objects.filter(recipient=self.alice, kind='new_post').exists())

    def test_unfollow_stops_new_post_notifications(self):
        self.client.force_login(self.bob)
        self.client.post(reverse('toggle_follow', args=['alice']))
        self.client.post(reverse('toggle_follow', args=['alice']))
        self.client.force_login(self.alice)
        self.client.post(reverse('new_post'), {'title': '取消关注后的文章', 'text': '正文'})
        self.assertFalse(Notification.objects.filter(recipient=self.bob, kind='new_post').exists())

    def test_following_list_privacy_setting(self):
        UserFollow.objects.create(follower=self.alice, followed=self.bob)
        profile, _ = UserProfile.objects.get_or_create(user=self.alice)
        profile.show_following = False
        profile.save(update_fields=['show_following'])

        url = reverse('user_profile', args=['alice'])
        other = self.client.get(url, {'tab': 'following'})
        self.assertContains(other, '设为私密')
        self.assertNotContains(other, 'bob')
        self.assertEqual(other.context['counts']['following'], 0)

        self.client.force_login(self.alice)
        own = self.client.get(url, {'tab': 'following'})
        self.assertContains(own, 'bob')

        # 账号设置里可以切换关注列表公开/私密
        r = self.client.post(reverse('account_settings'), {
            'action': 'privacy', 'show_posts': 'on',
            'show_collections': 'on', 'show_following': 'on', 'show_followers': 'on',
        })
        self.assertEqual(r.status_code, 302)
        profile.refresh_from_db()
        self.assertTrue(profile.show_following)
        self.assertTrue(profile.show_followers)


class AccountDeletionAndCategoryAccessTests(TestCase):
    """关注 PJAX、账号注销与新建分类权限。"""

    def setUp(self):
        self.owner = User.objects.create_user(username='owner', password=PASSWORD, is_staff=True)
        self.alice = User.objects.create_user(username='alice', password=PASSWORD)
        self.bob = User.objects.create_user(username='bob', password=PASSWORD)
        self.cat = Category.objects.create(name='已有分类')
        self.post = BlogPost.objects.create(title='爱丽丝的文章', text='正文', owner=self.alice)
        self.post.categories.add(self.cat)
        self.comment = Comment.objects.create(
            post=self.post, author='bob', content='鲍勃的评论', author_key=f'u:{self.bob.pk}',
        )

    def test_follow_pjax_post_returns_redirect_not_json_or_405(self):
        """PJAX 表单提交关注/取消关注时也返回重定向 HTML，不会触发 405。"""
        self.client.force_login(self.bob)
        url = reverse('toggle_follow', args=['alice'])
        r = self.client.post(url, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(r.status_code, 302)
        self.assertEqual(r.url, reverse('user_profile', args=['alice']))
        self.assertTrue(UserFollow.objects.filter(follower=self.bob, followed=self.alice).exists())

        r = self.client.post(url, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(r.status_code, 302)
        self.assertFalse(UserFollow.objects.filter(follower=self.bob, followed=self.alice).exists())

    def test_self_delete_requires_password_and_cleans_all_data(self):
        """用户凭密码注销自己的账号，连带清理文章、评论、清单、关注与影子记录。"""
        UserFollow.objects.create(follower=self.bob, followed=self.alice)
        MediaItem.objects.create(owner=self.alice, kind='game', title='星之梦', rating=Decimal('9.0'))
        ArticleFavorite.objects.create(visitor_key=f'u:{self.alice.pk}', post=self.post)
        Notification.objects.create(
            recipient=self.alice, kind='post_like', actor='bob', actor_key=f'u:{self.bob.pk}',
            post=self.post, dedup_key='like-test',
        )

        self.client.force_login(self.alice)
        url = reverse('delete_account')
        self.assertEqual(self.client.get(url).status_code, 405)
        wrong = self.client.post(url, {'password': 'wrong-password'})
        self.assertEqual(wrong.status_code, 302)
        self.assertTrue(User.objects.filter(pk=self.alice.pk).exists())

        r = self.client.post(url, {'password': PASSWORD})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(r.url, reverse('index'))
        self.assertFalse(User.objects.filter(pk=self.alice.pk).exists())
        self.assertFalse(BlogPost.objects.filter(pk=self.post.pk).exists())
        self.assertFalse(MediaItem.objects.filter(title='星之梦').exists())
        self.assertFalse(UserFollow.objects.exists())
        self.assertFalse(ArticleFavorite.objects.filter(visitor_key=f'u:{self.alice.pk}').exists())
        self.assertFalse(Notification.objects.filter(recipient=self.alice).exists())
        # 注销后已退出登录，账号设置页会跳转登录
        settings_page = self.client.get(reverse('account_settings'))
        self.assertEqual(settings_page.status_code, 302)
        self.assertIn(reverse('login'), settings_page.url)

    def test_site_owner_can_delete_other_user_account(self):
        """站主可在账号设置或个人主页注销其他用户，普通用户无权注销他人。"""
        self.client.force_login(self.bob)
        url = reverse('delete_user_account', args=['alice'])
        self.assertEqual(self.client.post(url).status_code, 403)
        self.assertTrue(User.objects.filter(pk=self.alice.pk).exists())

        self.client.force_login(self.owner)
        settings_page = self.client.get(reverse('account_settings'))
        self.assertContains(settings_page, '站主管理 · 注销其他用户账号')
        self.assertContains(settings_page, reverse('delete_user_account', args=['alice']))
        profile_page = self.client.get(reverse('user_profile', args=['alice']))
        self.assertContains(profile_page, '注销此账号')

        r = self.client.post(url)
        self.assertEqual(r.status_code, 302)
        self.assertEqual(r.url, reverse('index'))
        self.assertFalse(User.objects.filter(pk=self.alice.pk).exists())
        self.assertFalse(BlogPost.objects.filter(pk=self.post.pk).exists())
        self.assertTrue(User.objects.filter(pk=self.owner.pk).exists())

    def test_owner_cannot_delete_another_staff_account(self):
        self.other_staff = User.objects.create_user(
            username='staff2', password=PASSWORD, is_staff=True,
        )
        self.client.force_login(self.owner)
        r = self.client.post(reverse('delete_user_account', args=['staff2']))
        self.assertEqual(r.status_code, 302)
        self.assertTrue(User.objects.filter(pk=self.other_staff.pk).exists())

    def test_only_site_owner_can_create_categories(self):
        """普通用户写/编辑文章时看不到新建分类入口，伪造提交也不会创建分类。"""
        self.client.force_login(self.alice)
        new_page = self.client.get(reverse('new_post'))
        self.assertNotContains(new_page, 'id_new_categories')
        self.assertContains(new_page, '仅站主可新建分类')
        edit_page = self.client.get(reverse('edit_post', args=[self.post.pk]))
        self.assertNotContains(edit_page, 'id_new_categories')

        r = self.client.post(reverse('new_post'), {
            'title': '普通用户发文', 'text': '正文',
            'categories': [str(self.cat.pk)],
            'new_categories': '偷建分类',
        })
        self.assertEqual(r.status_code, 302)
        post = BlogPost.objects.get(title='普通用户发文')
        self.assertEqual(list(post.categories.values_list('name', flat=True)), ['已有分类'])
        self.assertFalse(Category.objects.filter(name='偷建分类').exists())

        r = self.client.post(reverse('edit_post', args=[self.post.pk]), {
            'title': '爱丽丝的文章', 'text': '正文',
            'categories': [str(self.cat.pk)],
            'new_categories': '编辑偷建分类',
        })
        self.assertEqual(r.status_code, 302)
        self.assertFalse(Category.objects.filter(name='编辑偷建分类').exists())

        # 站主仍可现场新建分类
        self.client.force_login(self.owner)
        owner_page = self.client.get(reverse('new_post'))
        self.assertContains(owner_page, 'id_new_categories')
        r = self.client.post(reverse('new_post'), {
            'title': '站主发文', 'text': '正文', 'new_categories': '站主专属分类',
        })
        self.assertEqual(r.status_code, 302)
        self.assertTrue(Category.objects.filter(name='站主专属分类').exists())


class FollowersListTests(TestCase):
    """个人主页粉丝列表板块与公开/私密设置。"""

    def setUp(self):
        self.alice = User.objects.create_user(username='alice', password=PASSWORD)
        self.bob = User.objects.create_user(username='bob', password=PASSWORD)
        self.carol = User.objects.create_user(username='carol', password=PASSWORD)
        UserFollow.objects.create(follower=self.bob, followed=self.alice)
        UserFollow.objects.create(follower=self.carol, followed=self.alice)

    def test_profile_has_followers_tab_and_list(self):
        url = reverse('user_profile', args=['alice'])
        home = self.client.get(url)
        self.assertContains(home, '粉丝列表')
        self.assertContains(home, f'href="{url}?tab=followers"')
        self.assertEqual(home.context['counts']['followers'], 2)

        page = self.client.get(url, {'tab': 'followers'})
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, 'bob')
        self.assertContains(page, 'carol')
        self.assertEqual([e['user'].username for e in page.context['list_users']], ['carol', 'bob'])

    def test_followers_list_privacy_hides_from_others_but_owner_sees_own(self):
        profile, _ = UserProfile.objects.get_or_create(user=self.alice)
        profile.show_followers = False
        profile.save(update_fields=['show_followers'])

        url = reverse('user_profile', args=['alice'])
        other = self.client.get(url, {'tab': 'followers'})
        self.assertContains(other, '粉丝列表设为私密')
        self.assertNotContains(other, 'bob')
        self.assertEqual(other.context['counts']['followers'], 0)
        self.assertContains(self.client.get(url), '🔒')

        self.client.force_login(self.alice)
        own = self.client.get(url, {'tab': 'followers'})
        self.assertContains(own, 'bob')
        self.assertContains(own, 'carol')
        self.assertEqual(own.context['counts']['followers'], 2)

    def test_followers_privacy_toggle_in_account_settings(self):
        self.client.force_login(self.alice)
        settings_page = self.client.get(reverse('account_settings'))
        self.assertContains(settings_page, '公开我的粉丝列表')

        r = self.client.post(reverse('account_settings'), {
            'action': 'privacy', 'show_posts': 'on',
            'show_collections': 'on', 'show_following': 'on',
        })
        self.assertEqual(r.status_code, 302)
        profile = UserProfile.objects.get(user=self.alice)
        self.assertFalse(profile.show_followers)
        self.assertTrue(profile.show_following)

        r = self.client.post(reverse('account_settings'), {
            'action': 'privacy', 'show_posts': 'on',
            'show_collections': 'on', 'show_following': 'on', 'show_followers': 'on',
        })
        self.assertEqual(r.status_code, 302)
        profile.refresh_from_db()
        self.assertTrue(profile.show_followers)


class CsrfOriginTests(TestCase):
    """公网反向代理场景下 CSRF Origin 校验：允许可信公网域名，拒绝未知来源。"""

    def setUp(self):
        self.user = User.objects.create_user(username='csrfuser', password=PASSWORD)

    def _login(self, origin, host='127.0.0.1:8000'):
        client = Client(enforce_csrf_checks=True)
        page = client.get(reverse('login'), HTTP_HOST=host)
        self.assertEqual(page.status_code, 200)
        token = client.cookies['csrftoken'].value
        return client.post(reverse('login'), {
            'username': 'csrfuser', 'password': PASSWORD,
            'csrfmiddlewaretoken': token,
        }, HTTP_HOST=host, HTTP_ORIGIN=origin)

    def test_public_origin_login_succeeds(self):
        r = self._login('https://yaegaki-blog.app.workbuddy.host')
        self.assertEqual(r.status_code, 302)
        self.assertEqual(int(r.wsgi_request.session['_auth_user_id']), self.user.pk)

    def test_unknown_origin_login_rejected(self):
        r = self._login('https://evil.example.com')
        self.assertEqual(r.status_code, 403)
