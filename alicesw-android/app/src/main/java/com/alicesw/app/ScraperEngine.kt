package com.alicesw.app

import okhttp3.OkHttpClient
import okhttp3.Request
import org.jsoup.Jsoup
import org.jsoup.nodes.Document
import java.util.concurrent.TimeUnit

/**
 * 爬取引擎 - 使用 OkHttp + Jsoup（替代 Python 的 Fetcher）
 */
object ScraperEngine {
    private const val BASE_URL = "https://www.alicesw.com"

    private val client = OkHttpClient.Builder()
        .connectTimeout(15, TimeUnit.SECONDS)
        .readTimeout(30, TimeUnit.SECONDS)
        .followRedirects(true)
        .addInterceptor { chain ->
            val req = chain.request().newBuilder()
                .header("User-Agent", "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36")
                .header("Referer", "https://www.google.com/")
                .header("Accept", "text/html,application/xhtml+xml")
                .build()
            chain.proceed(req)
        }
        .build()

    fun fetchUrl(url: String): String? {
        return fetch(url)
    }

    private fun fetch(url: String): String? {
        try {
            val req = Request.Builder().url(url).get().build()
            val resp = client.newCall(req).execute()
            if (resp.isSuccessful) {
                return resp.body?.string()
            }
        } catch (e: Exception) {
            e.printStackTrace()
        }
        return null
    }

    /** 搜索书籍 */
    fun search(keyword: String, page: Int = 1): SearchResult {
        val url = "$BASE_URL/search.html?q=$keyword&f=_all&page=$page"
        val html = fetch(url) ?: return SearchResult(emptyList(), 0, page, 0)

        val doc = Jsoup.parse(html)

        // 总结果数
        val totalText = doc.selectFirst(".errortips b")?.text() ?: "0"
        val total = totalText.replace(",", "").toIntOrNull() ?: 0

        val books = mutableListOf<Book>()
        val items = doc.select(".list-group-item")

        for (item in items) {
            val link = item.selectFirst("h5 a") ?: continue
            val href = link.attr("href")
            val rawTitle = link.text().trim().replace(Regex("^\\d+\\.\\s*"), "")
            val idMatch = Regex("/novel/(\\d+)").find(href)
            val id = idMatch?.groupValues?.get(1) ?: continue

            val author = item.selectFirst("a[href*=f=author]")?.text()?.trim() ?: ""

            val htmlStr = item.html()
            val wordsMatch = Regex("字数：([\\d.]+万?)").find(htmlStr)
            val words = wordsMatch?.groupValues?.get(1) ?: ""

            val descEl = item.selectFirst(".content-txt")
            val desc = descEl?.text()?.trim()?.take(150) ?: ""

            val statusEl = item.selectFirst("small")
            val status = statusEl?.text()?.trim() ?: ""

            val tags = item.select("a[href*=f=tag]").mapNotNull { it.text()?.trim() }

            books.add(Book(id, rawTitle, author, words, desc, status, tags))
        }

        return SearchResult(books, total, page, maxOf(1, (total + 9) / 10))
    }

    /** 获取章节列表 */
    fun getChapters(bookId: String): ChapterList {
        val url = "$BASE_URL/other/chapters/id/$bookId.html"
        val html = fetch(url) ?: return ChapterList(emptyList(), 0)

        val doc = Jsoup.parse(html)
        val chapters = mutableListOf<Chapter>()

        val muluList = doc.selectFirst(".mulu_list")
        if (muluList != null) {
            for (li in muluList.select("li a[href]")) {
                val href = li.attr("href")
                val text = li.text()?.trim() ?: ""
                if (href.contains("/book/") && text.isNotEmpty()) {
                    val fullUrl = if (href.startsWith("/")) "$BASE_URL$href" else href
                    chapters.add(Chapter(text, fullUrl))
                }
            }
        }

        return ChapterList(chapters, chapters.size)
    }

    /** 提取章节正文 */
    fun extractContent(html: String): String {
        val doc = Jsoup.parse(html)

        // Strategy 1: known content selectors
        val selectors = listOf(
            ".read-content", ".j_readContent", ".content", "#content",
            ".novel-content", ".article-content", "[class*=read-content]"
        )
        for (sel in selectors) {
            val el = doc.selectFirst(sel)
            if (el != null) {
                val pTexts = el.select("p").mapNotNull { p ->
                    val t = p.text()?.trim()
                    if (t?.isNotEmpty() == true) t else null
                }
                if (pTexts.isNotEmpty()) return pTexts.joinToString("\n")
                val text = el.text()?.trim()
                if (text?.length ?: 0 > 100) return text!!
            }
        }

        // Strategy 2: collect all visible paragraph text
        val skipWords = setOf("首页", "排行", "分类", "书架", "登录", "注册", "搜索", "推荐投票",
            "加入书架", "返回书页", "友情链接", "爱丽丝书屋", "上一章", "下一章",
            "全部章节", "最近阅读", "快速导航", "继续阅读")

        val paras = mutableListOf<String>()
        for (p in doc.select("body p")) {
            val t = p.text()?.trim() ?: continue
            if (t.length > 10 && skipWords.none { t.contains(it) }) {
                paras.add(t)
            }
        }
        if (paras.isNotEmpty()) return paras.joinToString("\n\n")

        return doc.selectFirst("body")?.text()?.trim() ?: ""
    }
}
