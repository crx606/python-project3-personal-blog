# 个人博客 —— Django 项目三（Yaegaki Erika）

基于 Django 开发的中文个人博客，博主为 **Yaegaki Erika**。访客无需登录即可认识博主、浏览并阅读全部文章；登录后的作者可以发布与编辑自己的文章，且只能编辑自己的文章。

## 运行环境要求

- Python 3.10+（已在 Python 3.13 上测试）
- Django 5.2（见 `requirements.txt`），无需额外第三方依赖

## 本地运行步骤

```bash
# 1. 进入项目目录
cd Blog

# 2. 创建并激活虚拟环境（可选，推荐）
python -m venv .venv
# Windows:  .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate

# 3. 安装依赖
pip install -r requirements.txt

# 4. 执行数据库迁移
python manage.py migrate

# 5. 创建演示账号、站点设置与示例内容
python manage.py seed_demo

# 6. 启动开发服务器
python manage.py runserver
```

在浏览器中打开 **http://127.0.0.1:8000/**。

> 随时可把数据恢复为初始示例：`python manage.py seed_demo --reset`

### 演示账号

| 用户名 | 角色 | 密码获取方式 |
|---|---|---|
| `Yaegaki_Erika` | 超级用户 / 博客作者（主账号） | 由 `seed_demo` 输出，不写入仓库 |
| `kai` | 第二个登录账号（用于权限测试） | 同上，与演示账号密码相同 |

为保护账号安全，本项目**不在源码与文档中保存任何明文密码**：

- 执行 `python manage.py seed_demo` 时，可先用环境变量指定密码，例如
  `BLOG_DEMO_PASSWORD=<你的密码> python manage.py seed_demo`；
- 未指定时脚本自动生成随机密码，并在终端**仅输出一次**（同时输出加密文章访问密码），请自行保存；
- 现场验证脚本同样通过环境变量读取密码：
  `BLOG_DEMO_PASSWORD=<你的密码> python evidence/verify_demo.py`。

博主 GitHub：<https://github.com/crx606>，本项目仓库：<https://github.com/crx606/python-project3-personal-blog>，联系邮箱：`1192846369@qq.com`。

## 功能一览

**基础功能**
- 文章**分类**（多对多、可多选；写文章时为勾选列表，点选后下方实时弹出「已选分类」标签，可点击 × 取消；并可现场输入新分类自动创建），首页可按分类筛选归类
- 首页文章卡片只显示**标题 + 封面 + 两行摘要**（不展示全文）；标题与封面均为可选，未填标题时以正文摘要作为展示标题，点击卡片进入全文详情页
- 支持**按时间**、**按阅读量**或**按点赞量**浏览文章（`?sort=time` / `?sort=views` / `?sort=likes`）
- 导航页：**关于我**（自我介绍可在前台 `/about/edit/` 或后台随时修改）、**友链**、**网站访问次数**（首页访问自动累加，显示在页脚）
- **深色 / 浅色主题切换**（偏好保存在浏览器本地）

**阅读功能**
- **目录自动生成**：正文支持 Markdown 标题（`##` / `###`），长文右侧自动生成可跳转目录并随滚动高亮
- **阅读进度条**：页面顶部实时显示阅读进度
- **阅读统计**：文章阅读量、点赞数、评论数，站点总访问次数
- **上一篇 / 下一篇**跳转

**互动功能**
- **评论系统**（支持回复、评论点赞 / 取消点赞，回复带缩进与「正在回复 @某人」提示；无需填写昵称，登录用户以账号名、游客以稳定的「游客+数字」身份发表）
- **评论删除**：文章作者可删除自己文章下的任意评论，评论者可删除自己发的评论（登录用户凭账号、游客凭会话令牌），他人评论不可删
- **点赞**（文章点赞 / 取消点赞可切换，用 session 防刷赞）
- **文章收藏**（`/favorites/`）：文章详情可收藏 / 取消收藏，收藏列表集中查看
- **个人记录**（`/history/`）：历史浏览、历史点赞（含已取消）、历史评论三个标签页，按访客标识记录（登录用户跨设备可见）
- **账号注册与设置**（`/accounts/register/`、`/accounts/settings/`）：昵称（用户名）全站唯一，可自行修改昵称与密码；修改昵称后旧昵称释放，可供其他用户注册新账号
- **留言板**
- **友链界面 + 友链申请表单**（申请默认「待审核」，在后台把状态改为「已通过」即展示）

**工具功能**
- **书影游清单**（`/collections/`）：**书籍 / 影视 / 游戏**三大板块，每块再分「想看(想玩) / 在看(在玩) / 看过(玩过) / 搁置 / 抛弃」五个状态小板块；后台「书影游清单」可增删条目与评分（**0–10 分，支持一位小数，模型校验器限制范围**）；前台支持切换板块、移出；资料卡与豆瓣搜索结果可一键加入对应板块。
- **音乐播放器与音乐列表**（`/music/`、`/api/music/`）：站主在「后台 → 音乐曲目」上传/删除音频文件（支持曲名、歌手、排序、启用），前台浮动播放器读取后台曲目，与内置 Web Audio 合成轻音乐、本地导入音频统一歌单；提供「☰ 音乐列表」查看歌单并点选播放；通过 PJAX 局部刷新 `<main>` + `sessionStorage` 状态记忆，**切换页面音乐不中断、全站持续播放**。本地导入不上传服务器。
- **游戏资料与评分查询**（`/games/`）：输入游戏名，一次对比 **erogamescape.org（批评空间 / EGS）**、**VNDB** 与 **Bangumi** 的评分与评分人数，并展示封面、游戏原名、游玩时长（VNDB）、制作商、游戏简介、标签（tags）与关联游戏（已去重）；封面由 `/game-cover/` 白名单代理转发，避免浏览器直连被网络屏蔽；Bangumi 优先走社区反代、失败回退官方，EGS 通过 NextMoe·未萌六源对齐接口取得。结果缓存 10 分钟，外部接口不可用时优雅降级。对应 JSON API `GET /api/games/?q=<游戏名>`
- **游戏 / 角色资料卡**（`/codex/`）：基于 NextMoe·未萌 API v2（六源对齐），按参考卡排版展示：
  - **游戏资料卡**（`mode=game`）：EGS · VNDB · BGM 三源评分与票数、封面、编号（如 `v56633`）、发售/开发/发行商/平台/引擎、分级、故事简介、标签与制作信息（角色、STAFF、声优、语言、版本、时长、关联作品），并附三站原站链接（批评空间统一指向 `erogamescape.org`）；卡内**标签、脚本、插画、SD原画、声优、角色、关联作品均可点击**直达对应档案；关联作品与角色所属作品按规范化标题去重（如「壳之少女 / 殻ノ少女」合并为一条）。
  - **角色档案**（`mode=character`）：头像、姓名与罗马名、编号（如 `c24596`）、生日/性别/身高/三围/血型/星座/距生日天数、CV、人物简介、所属作品、**可点击的角色属性标签**；所属作品可跳转到对应游戏资料卡，属性可跳转到同属性角色列表。
  - **属性找角色**（`mode=trait&trait=<属性ID>` 或 `q=<属性关键词>`）：基于本地属性索引（2637 条，离线瞬时匹配）搜索属性，查看带该属性的角色列表并可点进角色档案。
  - **标签搜游戏 / 标签档案**（`mode=tag`）：输入标签关键词按标签找游戏，展示匹配标签与热门标签；`tag=<标签ID>` 查看标签名称、作品总数、上位/细分标签与代表作品。
  - **制作人员档案**（`mode=person&person=<署名ID>` 或 `q=<姓名>`）：脚本 / 画师 / 声优的姓名、罗马名、别名、简介、原站链接，以及参与作品与担任职责。
  - **豆瓣书籍 / 影视**（`mode=book` / `mode=movie`）：接入豆瓣搜索建议与详情接口，展示评分、评分人数、作者/导演、简介、封面、标签与原站链接，可一键加入书影游五状态板块；封面经 `/game-cover/` 带 Referer 代理。
  - 对应 JSON API `GET /api/codex/?mode=game|character|trait|person|tag|book|movie&q=<名称>`。所有外部请求带超时、缓存与失败降级。
- **想玩清单**（`/wishlist/`）：与书影游「游戏-想玩」同步，展示从资料卡收藏的感兴趣游戏，站主登录后可增删。
- **浮动音乐播放器**：内置 Web Audio 合成轻音乐（离线可播），也可点「＋ 导入本地音频」选择本机音频文件（支持多选、进度条、切歌、音量、清空导入），音频通过浏览器本地 Blob URL 播放，不上传服务器。

**其他功能**
- **加密文章**（发布/编辑时勾选并设密码，密码哈希存储；输入密码解锁后 session 记住状态）
- **全文搜索**（标题与正文）
- **更新推送 / 邮件订阅**（订阅成功发送欢迎邮件；开发阶段输出到控制台，上线可在 `settings.py` 配置 SMTP）
- **API 输出文章列表**：`GET /api/posts/`，支持 `sort`、`category`、`tag`、`q`、`limit` 参数，返回 JSON

## 页面与 URL 映射

| URL | 视图 | 访问权限 | 作用 |
|---|---|---|---|
| `/` | `blogs.views.index` | 公开 | 作者卡片 + 文章列表（排序/分类/搜索） |
| `/posts/<id>/` | `blogs.views.post_detail` | 公开 | 全文、目录、上下篇、评论、点赞、加密解锁 |
| `/posts/new/` | `blogs.views.new_post` | 需登录 | `NewPostForm` 发布文章，作者设为当前用户 |
| `/posts/<id>/edit/` | `blogs.views.edit_post` | 仅作者 | `EditPostForm` 更新同一篇文章；非作者 403 |
| `/posts/<id>/like/` | `blogs.views.like_post` | 公开 | AJAX 点赞 / 取消点赞 |
| `/comments/<id>/like/` | `blogs.views.like_comment` | 公开 | AJAX 评论点赞 / 取消点赞 |
| `/about/`、`/about/edit/` | `about`、`about_edit` | 公开 / 管理员 | 关于我、前台修改资料 |
| `/friends/`、`/guestbook/` | 对应视图 | 公开 | 友链、留言板 |
| `/collections/`、`/collections/add/`、`/collections/status/`、`/collections/remove/` | `collections` 等 | 公开 / 登录 | 书影游三板块×五状态、加入/切换/移出 |
| `/games/`、`/api/games/` | `game_scores`、`api_game_scores` | 公开 | 游戏资料与评分对比（EGS + VNDB + Bangumi）、评分 API |
| `/codex/`、`/api/codex/` | `codex`、`api_codex` | 公开 | 游戏 / 角色 / 属性 / 标签 / 制作人员资料卡 + 豆瓣书籍影视、资料卡 API |
| `/wishlist/`、`/wishlist/add/`、`/wishlist/remove/` | `wishlist`、`wishlist_add`、`wishlist_remove` | 公开 / 登录 | 想玩清单展示、加入与移出 |
| `/game-cover/` | `game_cover` | 公开 | 游戏封面 / 角色头像 / 豆瓣封面白名单代理（含 NextMoe CDN、豆瓣 CDN） |
| `/music/`、`/api/music/` | `music_list`、`api_music` | 公开 | 音乐列表页、后台曲目 JSON API |
| `/subscribe/`、`/api/posts/` | `subscribe`、`api_posts` | 公开 | 邮件订阅、文章 API |
| `/accounts/login/`、`/accounts/logout/`、`/admin/` | Django | 公开 / 管理员 | 登录、退出、后台管理 |

## 数据模型

`blogs/models.py`：`SiteSettings`（单例站点设置，含作者信息与访问次数）、`Category`、`BlogPost`（`title`、`cover`、`text`、`date_added`、`owner` + 多分类 `categories`、阅读量、点赞、加密）、`Comment`、`GuestbookMessage`、`FriendLink`、`MediaItem`（书影游条目，三类×五状态，评分 0–10 小数）、`Subscriber`、`WishGame`（想玩清单，按 NextMoe `work_id` 唯一去重）、`MusicTrack`（后台上传的音频曲目）。

`owner` 随文章保存，重载后仍保留；删除用户时其文章级联删除。

## 作业访问规则（保持不变）

1. 游客可以打开 `/` 与 `/posts/<id>/`，阅读全部文章。
2. 游客试图访问 `/posts/new/` 或 `/posts/<id>/edit/` 时，会被重定向到 `/accounts/login/?next=...`。
3. `edit_post` 在**处理表单之前**校验 `post.owner != request.user`，非作者返回 HTTP 403（`Change refused`）。
4. `new_post` 保存时将 `post.owner` 设为 `request.user`；`edit_post` 使用 `instance=post`，因此是更新原记录而非新建记录。

## 测试与现场验证

```bash
python manage.py test blogs
```

131 项自动化测试覆盖作业规则与全部扩展功能（含首页精简卡片、标题/封面可选、分类勾选多选与已选弹出条、写文章现场创建分类、游戏评分对比、游戏/角色/属性/标签/制作人员/制作公司资料卡与互链跳转、Bangumi 动漫与动漫角色/声优资料卡、豆瓣书籍影视、书影游五状态入口与板块内搜索及 0–10 小数评分/短评修改、自定义头像上传与清除、文章图片/文档/压缩包上传与编辑器插入、文章点赞/取消点赞、评论回复与评论点赞/取消点赞、评论删除权限、浏览/点赞/评论历史、文章收藏、账号注册与昵称/密码修改及昵称释放复用、游客「游客+数字」身份与登录账号身份、音乐列表 API、想玩清单增删、音频导入入口的打桩测试）。现场复现：

```bash
python manage.py runserver 127.0.0.1:8000
# 另开一个终端：
python evidence/verify_demo.py
```

记录保存在 `evidence/demo-transcript.txt`。

## 项目结构

```
Blog/
├── Blog/                 # 项目配置与 URL 路由
├── blogs/                # 应用：模型、表单、视图、后台、测试、工具、模板、静态文件
│   ├── utils.py                       # Markdown 渲染与目录生成
│   ├── context_processors.py          # 全局站点上下文
│   ├── management/commands/seed_demo.py
│   └── static/blogs/style.css
├── templates/            # 基础模板与各功能页面
├── evidence/             # 现场验证脚本与运行记录
├── screenshots/          # 报告所用网站运行截图（首页、详情、登录、编辑、403）
├── REPORT.tex            # 中文实验报告 LaTeX 源码（XeLaTeX / Overleaf 编译）
├── requirements.txt
└── manage.py
```

## 项目三提交清单

按作业要求提交 **GitHub 仓库链接**：<https://github.com/crx606/python-project3-personal-blog>（含 Django 源码、依赖 `requirements.txt`、本中文 `README.md`、`REPORT.tex`、`screenshots/` 运行截图与 `evidence/` 现场验证记录）。

`REPORT.tex` 为 XeLaTeX 中文实验报告源码（正文不足 5 页、左图右文垂直居中排版、含矢量流程图与网站运行截图、本人贡献部分红色高亮、开发困难与 bug 的人机协同排错记录），可在 Overleaf 中直接编译预览。评分规则：项目成绩 =（代码 30 分 + 报告 70 分）× 面试系数（0.6–1.0）。
