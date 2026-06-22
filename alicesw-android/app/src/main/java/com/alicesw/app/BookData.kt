package com.alicesw.app

import com.google.gson.annotations.SerializedName

data class Book(
    val id: String,
    val title: String,
    val author: String = "",
    val words: String = "",
    val desc: String = "",
    val status: String = "",
    val tags: List<String> = emptyList()
)

data class SearchResult(
    val books: List<Book>,
    val total: Int,
    val page: Int,
    @SerializedName("total_pages") val totalPages: Int
)

data class Chapter(
    val title: String,
    val url: String
)

data class ChapterList(
    val chapters: List<Chapter>,
    val total: Int
)
