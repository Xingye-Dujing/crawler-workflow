"""小红书：帖子标题（搜索出卡片）、帖子正文（按链接爬正文）与评论采集。"""

from capabilities_kernel.platform import Field, Mode, platform_manifest
from capabilities_kernel.platforms._fields import (
    ACCOUNT,
    BACKEND_FIELDS,
    INPUT_COLUMN,
    KEYWORD,
    RECOLLECT,
    TARGET,
    comment_mode,
)

MANIFEST = platform_manifest(
    'xiaohongshu',
    order=30,
    modes=(
        # 帖子标题：关键词 → 搜索结果卡片，不点进帖子。先快速拿到笔记链接，正文另走 posts_body。
        Mode(
            key='posts_titles',
            label_key='settings.collectPostTitles',
            handler='search',
            fields=(KEYWORD, TARGET, *BACKEND_FIELDS, ACCOUNT, RECOLLECT),
            collects='dom_scroll',
        ),
        # 帖子正文：给笔记链接，逐篇打开读正文及相关数据。设置形态照评论模式，但不走评论引擎、不采评论。
        Mode(
            key='posts_body',
            label_key='settings.collectPostBody',
            handler='posts_body',
            fields=(
                Field(
                    key='urls',
                    control='textarea',
                    label_key='settings.commentUrls',
                    name_key='field.urls',
                    required=True,
                    coerce='urls',
                    links_of='xiaohongshu',
                    placeholder='https://www.xiaohongshu.com/explore/...',
                    fed_by='input_column',
                ),
                INPUT_COLUMN,
                *BACKEND_FIELDS,
                ACCOUNT,
                RECOLLECT,
            ),
            collects='page_per_row',
        ),
        comment_mode('xiaohongshu', 'https://www.xiaohongshu.com/explore/...', collects='dom_scroll', replies=True),
    ),
    crawler='crawlers.platforms.xiaohongshu.crawler:XiaohongshuCrawler',
    summary='小红书：关键词搜索笔记标题链接，或对笔记链接采集正文及相关数据，或对笔记链接采集评论。',
    when_to_use='消费决策/种草类语料：先用帖子标题快速拿链接，再用帖子正文补正文，或对笔记下的评论互动。',
    when_not_to_use=('搜索结果页会滚动，无头模式更容易被重定向到登录页。',),
    # Measured twice in one hour: search answered fine, then the same saved session was redirected
    # to the login page minutes later while the user's own browser was still logged in.
    profile_recommended=True,
)
