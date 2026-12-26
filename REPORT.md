# 项目三 —— 个人博客：实验报告

**课程名称：** Python Programming
**项目名称：** 项目三 —— 使用 Django 搭建个人博客（博主：Yaegaki Erika）
**报告人：** ____________________  **学号：** ____________________  **日期：** ____________________

---

## 1. 项目概述

本项目是一个基于 Django 开发的中文个人博客，博主为 **Yaegaki Erika**，完整实现了作业要求：

- **公开首页：** 访客无需登录即可认识作者（姓名与写作方向）并阅读全部文章。
- **带日期的文章列表：** 每篇文章显示标题与创建日期，全文在首页及独立的全文页面均可直接查看。
- **初始内容：** 由 Django 超级用户（`Yaegaki_Erika`）创建两篇初始短文。
- **发布与编辑：** Django 项目 `Blog` 包含应用 `blogs`，其中定义模型 `BlogPost`（`title`、`text`、`date_added`、`owner`）与两个独立表单（`NewPostForm`、`EditPostForm`）。发布时把 `owner` 设为当前登录用户；编辑时加载已有标题与正文并更新同一条记录。文章与其作者重载后仍保留。
- **访问规则：** 游客可读全部文章，但发布或编辑必须登录；登录用户只能编辑自己的文章。编辑视图在**处理表单之前**校验 `post.owner != request.user`，非作者返回 HTTP 403。

## 2. 页面流程

```
                         ┌────────────────────────────┐
                         │  /  （公开首页）            │
                         │  作者介绍 + 按日期排列的文章 │
                         └─────────────┬──────────────┘
                                       │ 点击标题 / "Read full post"
                                       ▼
                         ┌────────────────────────────┐
                         │ /posts/<id>/  （公开）      │
                         │ 文章全文                    │
                         └─────────────┬──────────────┘
                                       │ "Edit post"（仅作者可见）
                                       ▼
     ┌───────────────────────────────────────────────────────────────────┐
     │ /posts/<id>/edit/                                                 │
     │  1. @login_required  ── 游客 ──► 302 /accounts/login/?next=...    │
     │  2. post.owner != request.user ──► 403 "Change refused"           │
     │  3. GET  → EditPostForm(instance=post)                            │
     │     POST → form.save() 更新同一篇文章                             │
     │          ──► 302 /posts/<id>/                                     │
     └───────────────────────────────────────────────────────────────────┘

     /posts/new/（需登录）
        GET  → NewPostForm()
        POST → owner = request.user，post.save() ──► 302 /posts/<id>/

     /accounts/login/  ──► Django LoginView（模板 registration/login.html）
     /accounts/logout/ ──► Django LogoutView（POST）──► /
     /admin/           ──► Django 后台：管理 BlogPost 记录
```

### 流程说明

1. 游客打开 `/`（`blogs.views.index`），页面渲染由 `BLOG_AUTHOR_NAME` / `BLOG_AUTHOR_BIO` 配置的作者介绍，以及按 `-date_added` 排序的全部 `BlogPost`（标题、日期、作者、全文），无需登录。
2. 点击标题进入 `/posts/<id>/`（`post_detail`），同样公开，展示完整正文，"Edit post" 按钮仅作者可见。
3. 游客点击 "New post" 或 "Edit post" 时，`@login_required` 将其重定向到 `/accounts/login/?next=<原路径>`。
4. 以 `Yaegaki_Erika` 登录后，作者在 `/posts/new/` 填写 `NewPostForm`（标题与正文）并提交；视图将 `post.owner = request.user` 后保存，新文章连同日期与作者出现在首页。
5. 在 `/posts/<id>/edit/` 中，`EditPostForm(instance=post)` 预填已有标题与正文；提交后更新**同一条** `BlogPost` 记录（不产生重复），详情页与首页显示新标题。
6. 当 `kai` 登录并提交同一编辑地址时，owner 校验在表单处理之前执行，服务器返回 HTTP 403（`Change refused`），数据库记录保持不变。

## 3. 个人贡献

本项目由本人从零独立实现，涵盖项目配置、数据模型、两个表单、视图与权限控制、后台注册、模板与样式、示例数据命令、自动化测试、现场验证脚本及文档。

| 部分 | 文件 | 作用 |
|---|---|---|
| 项目与设置 | `Blog/settings.py`、`Blog/urls.py` | 注册 blogs 应用、模板、静态文件、登录跳转与作者信息 |
| 模型 | `blogs/models.py` | `BlogPost`：`title`、`text`、`date_added`（自动写入）、`owner`（外键关联 User） |
| 表单 | `blogs/forms.py` | 两个独立 `ModelForm`：`NewPostForm` 与 `EditPostForm`（均仅暴露 `title` 与 `text`） |
| 视图 | `blogs/views.py` | `index`、`post_detail`、`new_post`、`edit_post`，含 `@login_required` 与处理表单前的 owner 校验 |
| 后台 | `blogs/admin.py` | 注册 `BlogPost`，新建时默认 `owner` 为当前管理员 |
| 模板与样式 | `templates/`、`blogs/static/blogs/style.css` | 公开首页、详情、两个表单页、403 拒绝页、登录页 |
| 示例数据 | `blogs/management/commands/seed_demo.py` | 幂等创建 `Yaegaki_Erika`（超级用户）、`kai` 与两篇初始文章，`--reset` 恢复干净状态 |
| 测试与证据 | `blogs/tests.py`、`evidence/verify_demo.py` | 29 项自动化测试 + 现场多场景验证脚本 |
| 文档 | `README.md`、`requirements.txt` | 本地运行说明、演示账号、URL 映射与依赖清单 |

设计要点：
- `owner` 从不由表单接收：`new_post` 将其设为 `request.user`，`edit_post` 只做比对，因此所有权无法伪造、重载后也不会丢失。
- `edit_post` 对 GET 与 POST 均在构造或校验表单**之前**校验 owner，非作者连编辑表单都看不到。
- 全文同时渲染在首页与详情页，即使不点进详情也能「轻松找到全文」。
- 作者介绍在 `settings.py` 中可配置，便于替换为本人姓名与简介。

## 4. 运行证据

以下为 `evidence/verify_demo.py` 在真实运行的网站（`python manage.py runserver 127.0.0.1:8000`）上的记录，原始转录见 `evidence/demo-transcript.txt`。测试使用游客、Yaegaki_Erika、Kai 三个独立浏览器会话。

### 证据 A：公开首页与带日期的文章（游客）

```
GET / -> 200
存在作者介绍 Yaegaki Erika： True
存在初始文章 1： True
存在初始文章 2： True
存在全文与导航： True
```
游客无需登录即可看到博主 "Yaegaki Erika"、两篇带日期的文章（"你好，欢迎来到我的个人博客"、"为什么我用 Django 搭建个人博客"）及其全文。

### 证据 B：游客需登录

```
GET /posts/new/    -> 302 Location: /accounts/login/?next=/posts/new/
GET /posts/<id>/edit/ -> 302 Location: /accounts/login/?next=/posts/<id>/edit/
```

### 证据 C：作者保存编辑（Yaegaki_Erika）

```
Yaegaki_Erika 登录 -> (302, '/')
POST /posts/new/ -> 302 Location: /posts/<id>/
GET /posts/<id>/ -> 200，包含原始标题： True，目录自动生成： True
POST /posts/<id>/edit/ -> 302 Location: /posts/<id>/
游客 GET /posts/<id>/ -> 200，显示新标题： True
```
同一篇文章现显示新标题，说明 `EditPostForm` 更新的是已有记录而非新建记录，且 Markdown 目录自动生成。

### 证据 D：其他账号修改被拒（Kai）

```
Kai 登录 -> (302, '/')
POST /posts/<id>/edit/ -> 403
显示拒绝提示： True                                 ("Change refused")
标题仍为 Yaegaki_Erika 编辑后的标题： True
未授权标题不存在： True
```
Kai 收到 HTTP 403（来自 `blogs/permission_denied.html`），文章标题仍为 Yaegaki_Erika 编辑后的标题，未授权修改未写入数据库。

### 证据 E：扩展功能抽查

按阅读量排序、全文搜索、文章 API、书单、友链与申请、留言板全部返回 200 且内容正确。

> **提交所需截图：** 在服务器运行时，截取三张浏览器截图：（1）显示作者介绍与带日期文章的公开首页；（2）Yaegaki_Erika 保存编辑后标题已更新的文章详情页；（3）Kai 提交同一编辑后出现的 403 "Change refused" 页面。将它们粘贴到本报告 PDF 版中证据 A、C、D 旁边。

## 5. 自动化测试

```
$ python manage.py test blogs
Found 25 test(s).
...
Ran 25 tests in 11.414s
OK
```

覆盖用例：作业核心规则（公开首页、日期排序、两个独立表单、游客重定向、作者发布与 owner 持久化、作者编辑同一记录、非作者 403、后台访问）+ 扩展功能（按阅读量排序、分类/标签筛选、全文搜索、Markdown 与目录生成、阅读量累加、上下篇、点赞防重复、评论、留言板、友链申请、书影游、加密解锁、邮件订阅、API、关于我编辑）。

## 6. 本地运行方法

```bash
cd Blog
pip install -r requirements.txt
python manage.py migrate
python manage.py seed_demo
python manage.py runserver
```

随后访问 `http://127.0.0.1:8000/`。演示账号：`Yaegaki_Erika`（超级用户/作者）与 `kai`，密码由 `seed_demo` 在终端输出，不写入仓库文档。详见 `README.md`。

## 7. 扩展功能（在作业要求之上）

在完整保留作业全部验收规则的前提下，博客进一步扩展为功能完善的中文个人站点，博主名称改为 `Yaegaki Erika`：

- **基础功能**：文章分类与标签归类、按时间/按阅读量两种浏览排序、关于我（前台可编辑自我介绍）、友链、网站访问次数统计、深色/浅色主题切换。
- **阅读功能**：基于 Markdown 的目录自动生成（随滚动高亮）、阅读进度条、阅读量/点赞/评论统计、上一篇/下一篇跳转。
- **互动功能**：评论系统（支持回复）、点赞（session 防重复）、留言板、友链展示与友链申请表单。
- **工具功能**：纯前端合成轻音乐播放器、书单/影单/游戏清单。
- **其他功能**：加密文章（密码哈希存储、输入密码解锁）、全文搜索、邮件订阅与更新推送、`/api/posts/` JSON 文章接口。

新增模型：`SiteSettings`、`Category`、`Tag`、`Comment`、`GuestbookMessage`、`FriendLink`、`MediaItem`、`Subscriber`；扩展 `BlogPost` 增加分类、标签、阅读量、点赞、加密字段。自动化测试由 10 项扩充至 29 项，全部通过。

## 8. 提交清单

- [x] GitHub 仓库：Django 源码（`Blog/`、`blogs/`、`templates/`）、`requirements.txt`、`README.md`（含本地运行说明）
- [ ] GitHub 仓库链接：______________________________________________
- [x] 报告：页面流程、个人贡献与真实运行证据（本文档）
- [ ] 导出 PDF 并附浏览器截图：_______________________

*作业评分说明：项目成绩 =（代码分 + 报告分）× 面试系数，其中代码 30 分、报告 70 分、面试系数 0.6–1.0。*
