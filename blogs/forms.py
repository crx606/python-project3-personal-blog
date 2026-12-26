"""发布、编辑文章及互动功能所用的表单。"""

from django import forms
from django.contrib.auth import get_user_model

from .models import (
    BlogPost, Comment, FriendLink, GuestbookMessage, SiteSettings, Subscriber,
    UserProfile,
)


class NewPostForm(forms.ModelForm):
    """仅用于发布新文章的表单。

    owner、views、likes 由视图自动设置，不接受用户输入。
    标题、封面均为可选；分类与标签可多选，也可在写文章时现场创建新分类/新标签。
    """

    plain_password = forms.CharField(
        label='访问密码', required=False, widget=forms.PasswordInput,
        help_text='勾选「加密文章」后填写',
    )
    new_categories = forms.CharField(
        label='新建分类', required=False,
        widget=forms.TextInput(attrs={
            'class': 'form-control', 'placeholder': '多个分类用逗号分隔，例如：随笔, 游戏考据',
        }),
        help_text='仅站主可用：输入不存在的分类名会自动创建，多个用逗号分隔',
    )

    class Meta:
        model = BlogPost
        fields = ['title', 'cover', 'text', 'categories', 'is_encrypted']
        labels = {
            'title': '标题（可选）', 'cover': '封面图片（可选）',
            'text': '正文（支持 Markdown，可选）',
            'categories': '分类（可多选）',
            'is_encrypted': '加密文章',
        }
        widgets = {
            'title': forms.TextInput(attrs={
                'placeholder': '可留空，留空时列表显示正文摘要作为标题', 'class': 'form-control',
            }),
            'cover': forms.ClearableFileInput(attrs={'class': 'form-control', 'accept': 'image/*'}),
            'text': forms.Textarea(attrs={
                'placeholder': '在这里写下全文，支持 ## 标题、**加粗** 等 Markdown 语法…',
                'rows': 14, 'class': 'form-control',
            }),
            'categories': forms.CheckboxSelectMultiple(attrs={'class': 'category-checkbox-list'}),
        }

    def clean_cover(self):
        """限制封面图片大小不超过 5 MB。"""
        image = self.cleaned_data.get('cover')
        if image and image.size > 5 * 1024 * 1024:
            raise forms.ValidationError('封面图片不能超过 5 MB，请压缩后再上传。')
        return image


class EditPostForm(forms.ModelForm):
    """仅用于编辑已有文章的表单。

    加载原有的标题与正文，提交后更新同一条记录。
    """

    plain_password = forms.CharField(
        label='新访问密码', required=False, widget=forms.PasswordInput,
        help_text='留空则保留原密码；勾选「加密文章」但未设置过密码时请填写',
    )
    new_categories = forms.CharField(
        label='新建分类', required=False,
        widget=forms.TextInput(attrs={
            'class': 'form-control', 'placeholder': '多个分类用逗号分隔',
        }),
        help_text='仅站主可用：输入不存在的分类名会自动创建',
    )

    class Meta:
        model = BlogPost
        fields = ['title', 'cover', 'text', 'categories', 'is_encrypted']
        labels = {
            'title': '标题（可选）', 'cover': '封面图片（可选）',
            'text': '正文（支持 Markdown，可选）',
            'categories': '分类（可多选）',
            'is_encrypted': '加密文章',
        }
        widgets = {
            'title': forms.TextInput(attrs={'class': 'form-control'}),
            'cover': forms.ClearableFileInput(attrs={'class': 'form-control', 'accept': 'image/*'}),
            'text': forms.Textarea(attrs={'rows': 14, 'class': 'form-control'}),
            'categories': forms.CheckboxSelectMultiple(attrs={'class': 'category-checkbox-list'}),
        }

    def clean_cover(self):
        image = self.cleaned_data.get('cover')
        if image and image.size > 5 * 1024 * 1024:
            raise forms.ValidationError('封面图片不能超过 5 MB，请压缩后再上传。')
        return image


class CommentForm(forms.ModelForm):
    """文章评论表单。"""

    class Meta:
        model = Comment
        fields = ['author', 'content']
        labels = {'author': '昵称', 'content': '评论内容'}
        widgets = {
            'author': forms.TextInput(attrs={
                'placeholder': '怎么称呼你？', 'class': 'form-control', 'maxlength': 50,
            }),
            'content': forms.Textarea(attrs={
                'placeholder': '写下你的想法…', 'class': 'form-control', 'rows': 3,
            }),
        }


class GuestbookForm(forms.ModelForm):
    """留言板表单。"""

    class Meta:
        model = GuestbookMessage
        fields = ['author', 'content']
        labels = {'author': '昵称', 'content': '留言'}
        widgets = {
            'author': forms.TextInput(attrs={
                'placeholder': '你的名字', 'class': 'form-control', 'maxlength': 50,
            }),
            'content': forms.Textarea(attrs={
                'placeholder': '留下一句话吧～', 'class': 'form-control', 'rows': 3,
            }),
        }


class FriendLinkApplyForm(forms.ModelForm):
    """友链申请表单（提交后默认待审核）。"""

    class Meta:
        model = FriendLink
        fields = ['name', 'url', 'description']
        labels = {'name': '站点名称', 'url': '站点地址', 'description': '站点简介'}
        widgets = {
            'name': forms.TextInput(attrs={'placeholder': '例如：某人的博客', 'class': 'form-control'}),
            'url': forms.URLInput(attrs={'placeholder': 'https://example.com', 'class': 'form-control'}),
            'description': forms.TextInput(attrs={'placeholder': '一句话介绍你的站点', 'class': 'form-control'}),
        }


class SubscribeForm(forms.ModelForm):
    """邮件订阅表单。"""

    class Meta:
        model = Subscriber
        fields = ['email']
        labels = {'email': '电子邮箱'}
        widgets = {
            'email': forms.EmailInput(attrs={
                'placeholder': 'you@example.com', 'class': 'form-control',
            }),
        }


class ProfileForm(forms.ModelForm):
    """「关于我」前台可编辑表单，支持上传自定义头像图片。"""

    avatar_image = forms.ImageField(
        label='上传头像图片', required=False,
        widget=forms.ClearableFileInput(attrs={'class': 'form-control', 'accept': 'image/*'}),
        help_text='支持 JPG/PNG/GIF/WebP 等图片，最大 2 MB；上传后优先于「头像文字」显示',
    )
    clear_avatar = forms.BooleanField(
        label='清除已上传的头像图片（恢复使用头像文字）', required=False,
    )

    class Meta:
        model = SiteSettings
        fields = ['author_name', 'author_bio', 'author_avatar', 'avatar_image',
                  'clear_avatar', 'location', 'email', 'github']
        labels = {
            'author_name': '博主名称', 'author_bio': '自我介绍', 'author_avatar': '头像文字',
            'location': '所在地', 'email': '联系邮箱', 'github': 'GitHub 链接',
        }
        widgets = {
            'author_name': forms.TextInput(attrs={'class': 'form-control'}),
            'author_bio': forms.Textarea(attrs={'class': 'form-control', 'rows': 6}),
            'author_avatar': forms.TextInput(attrs={'class': 'form-control', 'maxlength': 4}),
            'location': forms.TextInput(attrs={'class': 'form-control'}),
            'email': forms.EmailInput(attrs={'class': 'form-control'}),
            'github': forms.URLInput(attrs={'class': 'form-control'}),
        }

    def clean_avatar_image(self):
        """限制头像图片大小不超过 2 MB。"""
        image = self.cleaned_data.get('avatar_image')
        if image and image.size > 2 * 1024 * 1024:
            raise forms.ValidationError('头像图片不能超过 2 MB，请压缩后再上传。')
        return image


class RegisterForm(forms.Form):
    """注册表单：昵称（用户名）全局唯一，修改后释放可被他人重新注册。"""

    username = forms.CharField(
        label='昵称（登录用户名）', max_length=30,
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': '想使用的昵称'}),
    )
    password1 = forms.CharField(
        label='密码', widget=forms.PasswordInput(attrs={'class': 'form-control', 'placeholder': '设置密码'}),
    )
    password2 = forms.CharField(
        label='确认密码', widget=forms.PasswordInput(attrs={'class': 'form-control', 'placeholder': '再输入一次密码'}),
    )

    def clean_username(self):
        name = self.cleaned_data['username'].strip()
        if not name:
            raise forms.ValidationError('昵称不能为空。')
        if get_user_model().objects.filter(username__iexact=name).exists():
            raise forms.ValidationError('这个昵称已被使用，请换一个。')
        return name

    def clean(self):
        cleaned = super().clean()
        if cleaned.get('password1') and cleaned.get('password2') \
                and cleaned['password1'] != cleaned['password2']:
            self.add_error('password2', '两次输入的密码不一致。')
        return cleaned

    def save(self):
        return get_user_model().objects.create_user(
            username=self.cleaned_data['username'],
            password=self.cleaned_data['password1'],
        )


class AccountProfileForm(forms.ModelForm):
    """账号昵称修改表单：校验唯一性时排除当前用户自己。"""

    class Meta:
        model = get_user_model()
        fields = ['username']
        labels = {'username': '昵称（登录用户名）'}
        widgets = {'username': forms.TextInput(attrs={'class': 'form-control', 'maxlength': 30})}

    def clean_username(self):
        name = self.cleaned_data['username'].strip()
        if not name:
            raise forms.ValidationError('昵称不能为空。')
        qs = get_user_model().objects.filter(username__iexact=name)
        if self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise forms.ValidationError('这个昵称已被使用，请换一个。')
        return name


class UserAvatarForm(forms.ModelForm):
    """账号设置中的个人头像上传表单。"""

    avatar = forms.ImageField(
        label='上传个人头像', required=False,
        widget=forms.ClearableFileInput(attrs={'class': 'form-control', 'accept': 'image/*'}),
        help_text='支持 JPG/PNG/GIF/WebP 等图片，最大 2 MB；上传后显示在文章与评论旁',
    )
    clear_avatar = forms.BooleanField(
        label='清除已上传的头像（恢复默认文字头像）', required=False,
    )

    class Meta:
        model = UserProfile
        fields = ['avatar', 'clear_avatar']

    def clean_avatar(self):
        image = self.cleaned_data.get('avatar')
        if image and image.size > 2 * 1024 * 1024:
            raise forms.ValidationError('头像图片不能超过 2 MB，请压缩后再上传。')
        return image


class UserPrivacyForm(forms.ModelForm):
    """个人主页隐私设置：控制文章列表、书影游评价、关注与粉丝列表是否对他人公开。"""

    class Meta:
        model = UserProfile
        fields = ['show_posts', 'show_collections', 'show_following', 'show_followers']
        labels = {
            'show_posts': '公开我发布的文章',
            'show_collections': '公开我的书影游评分与短评',
            'show_following': '公开我的关注列表',
            'show_followers': '公开我的粉丝列表',
        }
        help_texts = {
            'show_posts': '关闭后，其他人进入你的个人主页时看不到文章列表',
            'show_collections': '关闭后，其他人进入你的个人主页时看不到书影游评价',
            'show_following': '关闭后，其他人进入你的个人主页时看不到你关注了谁',
            'show_followers': '关闭后，其他人进入你的个人主页时看不到谁关注了你',
        }
        widgets = {
            'show_posts': forms.CheckboxInput(attrs={'class': 'privacy-checkbox'}),
            'show_collections': forms.CheckboxInput(attrs={'class': 'privacy-checkbox'}),
            'show_following': forms.CheckboxInput(attrs={'class': 'privacy-checkbox'}),
            'show_followers': forms.CheckboxInput(attrs={'class': 'privacy-checkbox'}),
        }
