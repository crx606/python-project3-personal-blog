"""
Blog 项目的 ASGI 配置。

将 ASGI 可调用对象暴露为模块级变量 ``application``。
更多信息参见：https://docs.djangoproject.com/en/5.2/howto/deployment/asgi/
"""

import os

from django.core.asgi import get_asgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'Blog.settings')

application = get_asgi_application()
