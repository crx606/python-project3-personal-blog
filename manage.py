#!/usr/bin/env python
"""Django 命令行管理工具入口（用于执行管理任务）。"""
import os
import sys


def main():
    """执行管理任务。"""
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'Blog.settings')
    try:
        from django.core.management import execute_from_command_line
    except ImportError as exc:
        raise ImportError(
            "无法导入 Django。请确认已安装 Django，并已加入 PYTHONPATH 环境变量；"
            "另外请检查是否忘记激活虚拟环境。"
        ) from exc
    execute_from_command_line(sys.argv)


if __name__ == '__main__':
    main()
