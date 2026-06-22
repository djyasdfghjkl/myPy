package com.novelreader.app

/** 小说 */
data class Novel(
    val title: String = "",
    val url: String = "",
    val excerpt: String = ""
)

/** 搜索返回 */
data class SearchResult(
    val results: List<Novel>,
    val total: Int
)

/** 章节 */
data class Chapter(
    val title: String,
    val url: String
)

/** 单本书（含章节列表） */
data class Book(
    val name: String,
    val chapters: List<Chapter>
)

/** 标签页返回（多本书，每本书独立合并下载） */
data class ChapterList(
    val books: List<Book>,
    val totalBooks: Int,
    val totalChapters: Int
)

/** 正文返回 */
data class ContentResult(
    val title: String,
    val content: String,
    val url: String
)
