package com.novelreader.app

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.Request
import org.jsoup.Jsoup
import org.jsoup.nodes.Document
import java.util.concurrent.TimeUnit
import java.util.regex.Pattern

/**
 * 爬取引擎 - 全部 suspend 函数，在后台线程执行
 * 目标网站: www.crazyhome2000.com
 */
object ScraperEngine {
    private const val BASE_URL = "https://www.crazyhome2000.com"

    private val client = OkHttpClient.Builder()
        .connectTimeout(15, TimeUnit.SECONDS)
        .readTimeout(30, TimeUnit.SECONDS)
        .followRedirects(true)
        .addInterceptor { chain ->
            val req = chain.request().newBuilder()
                .header("User-Agent", "Mozilla/5.0 (Linux; Android 12) AppleWebKit/537.36 Chrome/125.0.0.0 Mobile Safari/537.36")
                .header("Accept-Language", "zh-CN,zh;q=0.9")
                .build()
            chain.proceed(req)
        }
        .build()

    private suspend fun fetch(url: String): String? = withContext(Dispatchers.IO) {
        try {
            val req = Request.Builder().url(url).get().build()
            val resp = client.newCall(req).execute()
            if (resp.isSuccessful) resp.body?.string() else null
        } catch (e: Exception) {
            e.printStackTrace()
            null
        }
    }

    // ===== 搜索 =====

    suspend fun search(keyword: String): SearchResult = withContext(Dispatchers.IO) {
        val url = "$BASE_URL/?s=${keyword}"
        val html = fetch(url) ?: return@withContext SearchResult(emptyList(), 0)

        val doc = Jsoup.parse(html)
        val novels = mutableListOf<Novel>()
        val seen = mutableSetOf<String>()

        for (h in doc.select("h3 a[href], h2 a[href]")) {
            val link = h.attr("abs:href")
            val title = h.text()?.trim() ?: continue
            if (title.length < 3 || seen.contains(link)) continue
            seen.add(link)
            novels.add(Novel(title, link, ""))
        }

        if (novels.isEmpty()) {
            for (a in doc.select("a[href*=$BASE_URL]")) {
                val link = a.attr("abs:href")
                val title = a.text()?.trim() ?: continue
                if (title.length < 5 || seen.contains(link)) continue
                seen.add(link)
                novels.add(Novel(title, link, ""))
            }
        }

        SearchResult(novels, novels.size)
    }

    // ===== 章节列表（按书分组） =====

    suspend fun getChapters(tagSlug: String): ChapterList = withContext(Dispatchers.IO) {
        val url = "$BASE_URL/tag/$tagSlug/"
        val html = fetch(url) ?: return@withContext ChapterList(emptyList(), 0, 0)

        val doc = Jsoup.parse(html)
        val allLinks = mutableListOf<Pair<String, String>>() // (link, title)
        val seen = mutableSetOf<String>()

        // 策略1: h3.item-title（主要章节列表）
        for (h in doc.select("h3.item-title")) {
            val a = h.selectFirst("a[href]")
            if (a != null) {
                val link = a.attr("abs:href")
                val title = h.text()?.trim() ?: continue
                if (link.length < 10 || seen.contains(link)) continue
                if (link.contains("/tag/") || link.contains("/category/") || link.contains("/author/")) continue
                seen.add(link)
                allLinks.add(link to title)
            }
        }

        // 策略2: 全页链接补充（侧栏、相关推荐等处的章节链接）
        for (a in doc.select("a[href]")) {
            val link = a.attr("abs:href")
            if (link.contains("/tag/") || link.contains("/category/") || link.contains("/author/")
                || link.contains("/wp-") || link.contains("/page/") || link.contains("/login")
                || link.contains("/register") || link.contains("/profile") || link.contains("/account")
                || link.contains("javascript") || link.startsWith("#")) continue
            if (seen.contains(link)) continue

            val text = a.text()?.trim() ?: continue
            if (text.length < 5) continue
            // 排除明显的导航/页脚链接
            if (text == "profile" || text == "login" || text == "register"
                || text == "lost password" || text == "account setting") continue
            if (text.contains("首页") || text.contains("关于") || text.contains("联系")
                || text.contains("留言") || text.contains("RSS") || text.contains("归档")
                || text.contains("标签") || text.contains("最新") || text.contains("热门")
                || text.contains("阅读原文")) continue

            seen.add(link)
            allLinks.add(link to text)
        }

        // 按书名分组
        val bookMap = mutableMapOf<String, MutableList<Chapter>>()
        for ((link, title) in allLinks) {
            val bookName = extractBookName(title)
            if (bookName.isBlank() || bookName.length < 2) continue
            val list = bookMap.getOrPut(bookName) { mutableListOf() }
            if (list.none { it.url == link }) {
                list.add(Chapter(title, link))
            }
        }

        // 对每本书内的章节排序：正文 → IF → 同人，并按章节号升序
        val books = bookMap.map { (name, chapters) ->
            val sorted = chapters.sortedWith(Comparator { a, b ->
                val aIsIf = a.title.contains("IF")
                val bIsIf = b.title.contains("IF")
                val aIsTr = a.title.contains("同人")
                val bIsTr = b.title.contains("同人")
                val aOrder = if (aIsIf) 1 else if (aIsTr) 2 else 0
                val bOrder = if (bIsIf) 1 else if (bIsTr) 2 else 0
                if (aOrder != bOrder) aOrder.compareTo(bOrder)
                else extractNum(a.title).compareTo(extractNum(b.title))
            })
            Book(name, sorted)
        }.sortedByDescending { it.chapters.size } // 章节多的书排前面

        ChapterList(books, books.size, allLinks.size)
    }

    /** 从章节标题中提取书名（去掉 IF/同人/番外/章节号等后缀） */
    private fun extractBookName(title: String): String {
        val separators = listOf(" IF线", " IF", " 同人", " 番外", " 尾声")
        var bookName = title.trim()
        for (sep in separators) {
            if (bookName.contains(sep)) {
                bookName = bookName.substringBefore(sep).trim()
                break
            }
        }
        // 如果以数字开头，说明没有提取到书名
        if (bookName.matches(Regex("^\\d.*"))) return ""
        return bookName
    }

    private fun extractNum(title: String): Int {
        val m = Pattern.compile("\\d+").matcher(title)
        return if (m.find()) m.group().toIntOrNull() ?: 999 else 999
    }

    // ===== 正文 =====

    suspend fun getContent(url: String): ContentResult = withContext(Dispatchers.IO) {
        val html = fetch(url) ?: return@withContext ContentResult("", "", url)
        val doc = Jsoup.parse(html)

        var title = ""
        val titleEl = doc.selectFirst("h1.entry-title, h1")
        if (titleEl != null) title = titleEl.text()?.trim() ?: ""

        val content = extractContent(doc)
        ContentResult(title, content, url)
    }

    private fun extractContent(doc: Document): String {
        for (sel in listOf(".entry-content", ".post-content", ".article-content", ".content", "article")) {
            val el = doc.selectFirst(sel)
            if (el != null) {
                for (junk in listOf("script", "style", ".sharedaddy", ".share-end",
                        ".wpcnt", ".wpd-rating", ".yarpp-related", ".navigation",
                        ".comments-area", ".post-navigation",
                        "[class*=bookmark]", "[class*=share]", "[class*=social]",
                        "[class*=related]", ".sd-block")) {
                    el.select(junk).remove()
                }

                val paras = mutableListOf<String>()
                for (p in el.select("p")) {
                    val t = p.text()?.trim() ?: continue
                    if (t.length > 1) paras.add(t)
                }

                if (paras.isNotEmpty()) return paras.joinToString("\n\n")
                val text = el.text()?.trim() ?: ""
                if (text.length > 50) return text
            }
        }

        val paras = mutableListOf<String>()
        for (p in doc.select("body p")) {
            val t = p.text()?.trim() ?: continue
            if (t.length > 2) paras.add(t)
        }
        return if (paras.isNotEmpty()) paras.joinToString("\n\n") else ""
    }
}
