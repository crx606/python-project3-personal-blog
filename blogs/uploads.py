"""文章附件上传的安全校验、类型识别与文件命名。"""

import os
import uuid

# 允许上传的扩展名（图片、文档、压缩包、音视频、常见文本数据）
ALLOWED_EXTS = {
    # 图片（不含 svg，避免内嵌脚本带来 XSS 风险）
    '.png', '.jpg', '.jpeg', '.gif', '.webp', '.bmp', '.ico', '.avif',
    # 文档与电子书
    '.pdf', '.doc', '.docx', '.xls', '.xlsx', '.ppt', '.pptx',
    '.txt', '.md', '.rtf', '.csv', '.epub', '.mobi', '.odt', '.ods',
    # 压缩包
    '.zip', '.rar', '.7z', '.tar', '.gz', '.bz2', '.xz', '.tgz', '.tbz2',
    # 音频与视频
    '.mp3', '.wav', '.ogg', '.m4a', '.flac', '.aac', '.wma',
    '.mp4', '.webm', '.mov', '.avi', '.mkv', '.flv', '.wmv',
    # 纯文本数据
    '.json', '.xml', '.yaml', '.yml', '.log', '.sql', '.ini', '.conf',
}

# 明确禁止的可执行 / 脚本类型（即使有人改扩展名也不放行）
DANGEROUS_EXTS = {
    '.exe', '.bat', '.cmd', '.sh', '.bash', '.ps1', '.msi', '.dll', '.com',
    '.php', '.phtml', '.asp', '.aspx', '.jsp', '.js', '.mjs', '.html', '.htm',
    '.svg', '.jar', '.app', '.deb', '.rpm', '.dmg', '.scr', '.vbs',
}

MAX_UPLOAD_SIZE = 50 * 1024 * 1024  # 单文件最大 50 MB


def human_size(n):
    """把字节数格式化为易读大小，例如 1.2 MB。"""
    n = float(n or 0)
    for unit in ('B', 'KB', 'MB', 'GB'):
        if n < 1024 or unit == 'GB':
            return f'{n:.0f} {unit}' if unit == 'B' else f'{n:.1f} {unit}'
        n /= 1024
    return f'{n:.1f} GB'


def file_ext(filename):
    """返回小写扩展名（含点）。"""
    return os.path.splitext(filename or '')[1].lower()


def is_image_ext(ext):
    """判断扩展名是否为图片。"""
    return ext in {'.png', '.jpg', '.jpeg', '.gif', '.webp', '.bmp', '.ico', '.avif'}


def validate_upload(uploaded_file):
    """校验上传文件，返回 (是否通过, 错误信息, 扩展名)。"""
    name = uploaded_file.name or ''
    ext = file_ext(name)
    if not ext:
        return False, f'「{name}」没有文件扩展名，无法上传。', ext
    if ext in DANGEROUS_EXTS or ext not in ALLOWED_EXTS:
        return False, f'「{name}」的文件类型（{ext}）不允许上传。', ext
    if uploaded_file.size > MAX_UPLOAD_SIZE:
        return False, f'「{name}」超过 50 MB 上限，请压缩后再上传。', ext
    return True, '', ext


def safe_post_file_path(instance, filename):
    """为文章附件生成安全且唯一的存储路径，避免中文/特殊字符与重名。"""
    ext = file_ext(filename)
    if ext not in ALLOWED_EXTS:
        ext = '.bin'
    return f'post_files/{uuid.uuid4().hex}{ext}'


def safe_avatar_path(instance, filename):
    """为头像图片生成安全且唯一的存储路径。"""
    ext = file_ext(filename)
    if ext not in {'.png', '.jpg', '.jpeg', '.gif', '.webp', '.bmp', '.avif'}:
        ext = '.png'
    return f'avatar/{uuid.uuid4().hex}{ext}'


def safe_cover_path(instance, filename):
    """为文章封面图片生成安全且唯一的存储路径。"""
    ext = file_ext(filename)
    if ext not in {'.png', '.jpg', '.jpeg', '.gif', '.webp', '.bmp', '.avif'}:
        ext = '.png'
    return f'post_covers/{uuid.uuid4().hex}{ext}'
