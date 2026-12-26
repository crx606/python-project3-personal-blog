"""
Blog 项目的 WSGI 配置。

将 WSGI 可调用对象暴露为模块级变量 ``application``。
更多信息参见：https://docs.djangoproject.com/en/5.2/howto/deployment/wsgi/
"""

import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'Blog.settings')

application = get_wsgi_application()
