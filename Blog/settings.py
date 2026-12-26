"""
Blog 项目的 Django 设置文件。

由 'django-admin startproject' 使用 Django 5.2.20 生成。
关于本文件的更多信息，参见：
https://docs.djangoproject.com/en/5.2/topics/settings/
全部设置项及其默认值，参见：
https://docs.djangoproject.com/en/5.2/ref/settings/
"""

from pathlib import Path

# 用 BASE_DIR / '子目录' 的形式拼接项目内的路径
BASE_DIR = Path(__file__).resolve().parent.parent


# 快速上手用的开发配置——不适用于生产环境
# 参见 https://docs.djangoproject.com/en/5.2/howto/deployment/checklist/

# 安全警告：生产环境务必妥善保管 SECRET_KEY，不要外泄！
SECRET_KEY = 'django-insecure-_upp=32pcw3sus^z)q68wx#7imnfu@4(686%(e)5be93tf$7=a'

# 安全警告：生产环境切勿开启 DEBUG！
DEBUG = True

# 允许访问的主机：开发阶段放行本机与局域网（方便手机同 WiFi 预览）；上线前改为具体域名
ALLOWED_HOSTS = ['*']

# 公网反向代理可能不透传原始 Host，需显式信任前端来源，否则登录与所有 POST 表单会报 CSRF 403
CSRF_TRUSTED_ORIGINS = [
    'https://yaegaki-blog.app.workbuddy.host',
    'https://*.app.workbuddy.host',
    'http://127.0.0.1:8000',
    'http://localhost:8000',
    'http://192.168.1.6:8000',
]
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')


# 应用定义

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'blogs',  # 个人博客应用
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'Blog.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],  # 项目级模板目录
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'blogs.context_processors.blog_context',
            ],
        },
    },
]

WSGI_APPLICATION = 'Blog.wsgi.application'


# 数据库
# https://docs.djangoproject.com/en/5.2/ref/settings/#databases

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3',
    }
}


# 密码校验
# https://docs.djangoproject.com/en/5.2/ref/settings/#auth-password-validators

AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]


# 国际化
# https://docs.djangoproject.com/en/5.2/topics/i18n/

LANGUAGE_CODE = 'zh-hans'

TIME_ZONE = 'Asia/Shanghai'

USE_I18N = True

USE_TZ = True


# 静态文件（CSS、JavaScript、图片）
# https://docs.djangoproject.com/en/5.2/howto/static-files/

STATIC_URL = 'static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'

# 用户上传的头像、音频、文章附件等媒体文件
MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'
# 单个上传请求上限（允许文章附带较大的图片或压缩包）
DATA_UPLOAD_MAX_MEMORY_SIZE = 60 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024

# 默认主键字段类型
# https://docs.djangoproject.com/en/5.2/ref/settings/#default-auto-field

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# 个人博客的登录 / 登出跳转地址
LOGIN_URL = 'login'
LOGIN_REDIRECT_URL = 'index'
LOGOUT_REDIRECT_URL = 'index'

# 首页作者介绍（默认内容，实际以站点设置 SiteSettings 中的可编辑资料为准）
BLOG_AUTHOR_NAME = 'Yaegaki Erika'
BLOG_AUTHOR_BIO = (
    '你好，我是 Yaegaki Erika。这里记录我把想法一步步做成作品的过程，'
    '涉及 Python、Django、前端与各种有趣的小项目。欢迎随意逛逛。'
)

# 邮件发送配置（开发阶段输出到控制台；上线时改为 SMTP）
EMAIL_BACKEND = 'django.core.mail.backends.console.EmailBackend'
DEFAULT_FROM_EMAIL = '1192846369@qq.com'
