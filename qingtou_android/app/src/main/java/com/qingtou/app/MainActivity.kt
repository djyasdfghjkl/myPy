package com.qingtou.app

import android.Manifest
import android.annotation.SuppressLint
import android.content.ContentValues
import android.content.Context
import android.content.Intent
import android.content.SharedPreferences
import android.content.pm.PackageManager
import android.media.MediaScannerConnection
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Environment
import android.provider.MediaStore
import android.webkit.JavascriptInterface
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Toast
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.ContextCompat
import org.json.JSONArray
import org.json.JSONObject
import org.jsoup.Jsoup
import org.jsoup.nodes.Document
import org.jsoup.nodes.Element
import java.io.ByteArrayInputStream
import java.io.File
import java.io.FileOutputStream
import java.io.InputStream
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLDecoder
import java.security.MessageDigest
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.concurrent.Callable
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.Executors
import java.util.concurrent.Future
import java.util.concurrent.TimeUnit
import kotlin.math.min

class MainActivity : AppCompatActivity() {
    private lateinit var webView: WebView
    private lateinit var repository: LocalRepository
    private val downloadExecutor = Executors.newSingleThreadExecutor()
    private var pendingDownloadPayload: String? = null

    private val storagePermissionLauncher =
        registerForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
            if (granted) {
                pendingDownloadPayload?.let(::startNativeDownload)
                pendingDownloadPayload = null
            } else {
                toastOnUi("需要存储权限后才能保存到相册")
                publishDownloadResult(0, 0)
            }
        }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        repository = LocalRepository(applicationContext)
        webView = WebView(this)
        setContentView(webView)
        configureWebView()
        loadLocalPage()
    }

    override fun onDestroy() {
        webView.removeJavascriptInterface("AndroidApp")
        webView.destroy()
        downloadExecutor.shutdownNow()
        repository.shutdown()
        super.onDestroy()
    }

    @SuppressLint("SetJavaScriptEnabled")
    private fun configureWebView() {
        webView.settings.apply {
            javaScriptEnabled = true
            domStorageEnabled = true
            cacheMode = WebSettings.LOAD_DEFAULT
            mixedContentMode = WebSettings.MIXED_CONTENT_COMPATIBILITY_MODE
            allowFileAccess = true
            allowContentAccess = true
            builtInZoomControls = false
            displayZoomControls = false
            useWideViewPort = true
            loadWithOverviewMode = true
            javaScriptCanOpenWindowsAutomatically = true
            mediaPlaybackRequiresUserGesture = false
        }
        webView.isVerticalScrollBarEnabled = false
        webView.isHorizontalScrollBarEnabled = false
        webView.addJavascriptInterface(AndroidBridge(), "AndroidApp")
        webView.webChromeClient = WebChromeClient()
        webView.webViewClient = object : WebViewClient() {
            override fun shouldInterceptRequest(
                view: WebView?,
                request: WebResourceRequest?
            ): WebResourceResponse? {
                val url = request?.url ?: return super.shouldInterceptRequest(view, request)
                return if (url.host == APP_HOST && url.path == "/api/image") {
                    runCatching { repository.proxyImage(url) }
                        .getOrElse {
                            WebResourceResponse(
                                "text/plain",
                                "utf-8",
                                502,
                                "Bad Gateway",
                                mapOf(),
                                ByteArrayInputStream("image proxy failed".toByteArray())
                            )
                        }
                } else {
                    super.shouldInterceptRequest(view, request)
                }
            }

            override fun shouldOverrideUrlLoading(
                view: WebView?,
                request: WebResourceRequest?
            ): Boolean {
                val url = request?.url ?: return false
                if (url.host == APP_HOST) {
                    return false
                }
                return try {
                    startActivity(Intent(Intent.ACTION_VIEW, url))
                    true
                } catch (_: Throwable) {
                    false
                }
            }
        }
    }

    private fun loadLocalPage() {
        val html = assets.open("web/index.html").bufferedReader(Charsets.UTF_8).use { it.readText() }
        webView.loadDataWithBaseURL(APP_BASE_URL, html, "text/html", "utf-8", null)
    }

    private fun toastOnUi(message: String) {
        runOnUiThread {
            Toast.makeText(this, message, Toast.LENGTH_SHORT).show()
        }
    }

    private fun publishDownloadProgress(done: Int, total: Int) {
        runOnUiThread {
            webView.evaluateJavascript(
                "window.onNativeDownloadProgress && window.onNativeDownloadProgress($done,$total);",
                null
            )
        }
    }

    private fun publishDownloadResult(savedCount: Int, totalCount: Int) {
        runOnUiThread {
            webView.evaluateJavascript(
                "window.onNativeDownloadResult && window.onNativeDownloadResult($savedCount,$totalCount);",
                null
            )
        }
    }

    private fun needsLegacyStoragePermission(): Boolean {
        return Build.VERSION.SDK_INT <= Build.VERSION_CODES.P &&
            ContextCompat.checkSelfPermission(
                this,
                Manifest.permission.WRITE_EXTERNAL_STORAGE
            ) != PackageManager.PERMISSION_GRANTED
    }

    private fun queueDownload(payload: String) {
        if (needsLegacyStoragePermission()) {
            pendingDownloadPayload = payload
            storagePermissionLauncher.launch(Manifest.permission.WRITE_EXTERNAL_STORAGE)
            return
        }
        startNativeDownload(payload)
    }

    private fun startNativeDownload(payload: String) {
        downloadExecutor.execute {
            val items = mutableListOf<DownloadItem>()
            val array = runCatching { JSONArray(payload) }.getOrNull() ?: JSONArray()
            for (index in 0 until array.length()) {
                val item = array.optJSONObject(index) ?: continue
                val url = item.optString("url")
                if (url.isBlank()) continue
                items += DownloadItem(
                    url = url,
                    filename = item.optString("filename").ifBlank { "qingtou-${index + 1}.jpg" }
                )
            }
            if (items.isEmpty()) {
                toastOnUi("请选择图片后再下载")
                publishDownloadResult(0, 0)
                return@execute
            }

            var savedCount = 0
            items.forEachIndexed { index, item ->
                if (repository.saveImageToGallery(item) != null) {
                    savedCount += 1
                }
                publishDownloadProgress(index + 1, items.size)
            }
            if (savedCount > 0) {
                toastOnUi("已保存 $savedCount 张到相册")
            } else {
                toastOnUi("下载失败，请稍后重试")
            }
            publishDownloadResult(savedCount, items.size)
        }
    }

    inner class AndroidBridge {
        @JavascriptInterface
        fun fetchJson(url: String, method: String?, body: String?): String {
            return try {
                val data = repository.handleApi(url, method.orEmpty().ifBlank { "GET" }, body.orEmpty())
                JSONObject()
                    .put("ok", true)
                    .put("data", data)
                    .toString()
            } catch (error: Throwable) {
                JSONObject()
                    .put("ok", false)
                    .put("error", error.message ?: "请求失败")
                    .toString()
            }
        }

        @JavascriptInterface
        fun downloadImages(payload: String) {
            queueDownload(payload)
        }

        @JavascriptInterface
        fun openLatestDownloaded() {
            repository.openLatestDownloaded(this@MainActivity)
        }

        @JavascriptInterface
        fun openExternal(url: String) {
            val uri = runCatching { Uri.parse(url) }.getOrNull() ?: return
            runOnUiThread {
                runCatching {
                    startActivity(Intent(Intent.ACTION_VIEW, uri))
                }.onFailure {
                    toastOnUi("无法打开原站链接")
                }
            }
        }

        @JavascriptInterface
        fun toast(message: String) {
            toastOnUi(message)
        }
    }

    companion object {
        private const val APP_HOST = "app.local"
        private const val APP_BASE_URL = "https://app.local/"
    }
}

private data class SourceSpec(
    val id: String,
    val name: String,
    val category: String,
    val kind: String,
    val baseUrl: String,
    val referer: String,
    val detailMode: String,
    val listUrls: List<String>
)

private data class AlbumRecord(
    val id: String,
    val sourceId: String,
    val sourceName: String,
    val category: String,
    val title: String,
    val summary: String,
    val tags: List<String>,
    val detailUrl: String,
    val remoteCover: String,
    val imageCount: Int,
    val publishedAt: String,
    val referer: String,
    val imagesRaw: List<String> = emptyList()
)

private data class SourceStat(
    val id: String,
    val name: String,
    val category: String,
    val count: Int
)

private data class IndexSnapshot(
    val generatedAt: String,
    val albumTotal: Int,
    val albums: List<AlbumRecord>,
    val albumMap: Map<String, AlbumRecord>,
    val sources: List<SourceStat>,
    val categories: List<String>,
    val expiresAt: Long
)

private data class DetailCacheEntry(
    val expiresAt: Long,
    val detail: AlbumRecord
)

private data class CollectionState(
    val id: String,
    val name: String,
    val itemIds: MutableList<String>
)

private data class UserState(
    val favorites: MutableSet<String>,
    val collections: MutableList<CollectionState>
)

private data class DownloadItem(
    val url: String,
    val filename: String
)

private class LocalRepository(private val context: Context) {
    private val prefs: SharedPreferences =
        context.getSharedPreferences("qingtou_app_state", Context.MODE_PRIVATE)
    private val workExecutor = Executors.newFixedThreadPool(6)
    private val detailCache = ConcurrentHashMap<String, DetailCacheEntry>()
    private val userAgent =
        "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36"
    private val cacheFile = File(context.filesDir, "runtime_album_cache.json")
    private val indexLock = Any()

    @Volatile
    private var memoryIndex: IndexSnapshot? = loadDiskIndex()

    @Volatile
    private var lastDownloadedUri: Uri? = null

    fun shutdown() {
        workExecutor.shutdownNow()
    }

    fun handleApi(url: String, method: String, body: String): JSONObject {
        val requestUri = Uri.parse(
            if (url.startsWith("http://") || url.startsWith("https://")) url else "https://app.local$url"
        )
        val path = requestUri.path.orEmpty()
        return when {
            path == "/api/bootstrap" -> handleBootstrap(requestUri)
            path == "/api/albums" -> handleAlbums(requestUri)
            path.startsWith("/api/albums/") -> handleAlbumRoutes(path)
            path.startsWith("/api/favorites/") -> handleFavorites(path, method)
            path == "/api/collections" -> handleCollections(method, body)
            path.startsWith("/api/collections/") -> handleCollectionRoutes(path, method, body)
            else -> throw IllegalArgumentException("不支持的接口: $path")
        }
    }

    fun proxyImage(uri: Uri): WebResourceResponse {
        val remoteUrl = uri.getQueryParameter("url").orEmpty()
        if (remoteUrl.isBlank()) {
            return WebResourceResponse(
                "text/plain",
                "utf-8",
                400,
                "Bad Request",
                mapOf(),
                ByteArrayInputStream("missing url".toByteArray())
            )
        }
        val referer = uri.getQueryParameter("referer").orEmpty()
        val connection = openConnection(remoteUrl, referer)
        val mimeType = connection.contentType?.substringBefore(";") ?: guessMime(remoteUrl)
        val response = WebResourceResponse(
            mimeType,
            null,
            connection.inputStream
        )
        response.responseHeaders = mapOf("Cache-Control" to "public, max-age=86400")
        return response
    }

    fun saveImageToGallery(item: DownloadItem): Uri? {
        return runCatching {
            val target = resolveDownloadTarget(item.url)
            val bytes = fetchBytes(target.first, target.second)
            val safeName = sanitizeFilename(item.filename.ifBlank { "qingtou-${System.currentTimeMillis()}.jpg" })
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                saveWithMediaStore(bytes, safeName)
            } else {
                saveLegacy(bytes, safeName)
            }
        }.getOrNull()?.also { uri ->
            lastDownloadedUri = uri
            prefs.edit().putString(KEY_LAST_URI, uri.toString()).apply()
        }
    }

    fun openLatestDownloaded(activity: AppCompatActivity) {
        val uri = lastDownloadedUri
            ?: prefs.getString(KEY_LAST_URI, null)?.let(Uri::parse)
        if (uri == null) {
            Toast.makeText(activity, "还没有可查看的下载内容", Toast.LENGTH_SHORT).show()
            return
        }
        val intent = Intent(Intent.ACTION_VIEW).apply {
            setDataAndType(uri, "image/*")
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        }
        runCatching { activity.startActivity(intent) }
            .onFailure {
                Toast.makeText(activity, "当前设备无法直接打开已下载图片", Toast.LENGTH_SHORT).show()
            }
    }

    private fun handleBootstrap(requestUri: Uri): JSONObject {
        val refresh = requestUri.getQueryParameter("refresh") == "1"
        val index = getIndex(forceRefresh = refresh)
        return JSONObject()
            .put("generated_at", index.generatedAt)
            .put("album_total", index.albumTotal)
            .put("page_size", DEFAULT_PAGE_SIZE)
            .put("sources", JSONArray().apply {
                index.sources.forEach { source ->
                    put(
                        JSONObject()
                            .put("id", source.id)
                            .put("name", source.name)
                            .put("category", source.category)
                            .put("count", source.count)
                    )
                }
            })
            .put("categories", JSONArray(index.categories))
            .put("state", serializeState(index, loadState()))
    }

    private fun handleAlbums(requestUri: Uri): JSONObject {
        val index = getIndex(forceRefresh = false)
        val state = loadState()
        val page = requestUri.getQueryParameter("page")?.toIntOrNull()?.coerceAtLeast(1) ?: 1
        val pageSize = requestUri.getQueryParameter("page_size")?.toIntOrNull()
            ?.coerceIn(1, MAX_PAGE_SIZE) ?: DEFAULT_PAGE_SIZE
        val query = requestUri.getQueryParameter("query").orEmpty()
        val sourceId = requestUri.getQueryParameter("source_id").orEmpty().ifBlank { "all" }
        val category = requestUri.getQueryParameter("category").orEmpty().ifBlank { "all" }
        val view = requestUri.getQueryParameter("view").orEmpty().ifBlank { "all" }
        val collectionId = requestUri.getQueryParameter("collection_id").orEmpty()
        val sort = requestUri.getQueryParameter("sort").orEmpty().ifBlank { "default" }

        val filtered = filterAlbums(index, state, query, sourceId, category, view, collectionId, sort)
        val fromIndex = (page - 1) * pageSize
        val toIndex = min(filtered.size, fromIndex + pageSize)
        val pageItems = if (fromIndex >= filtered.size) emptyList() else filtered.subList(fromIndex, toIndex)
        return JSONObject()
            .put("items", JSONArray().apply { pageItems.forEach { put(serializeAlbum(it)) } })
            .put("page", page)
            .put("page_size", pageSize)
            .put("total", filtered.size)
            .put("has_more", toIndex < filtered.size)
            .put("generated_at", index.generatedAt)
            .put("album_total", index.albumTotal)
    }

    private fun handleAlbumRoutes(path: String): JSONObject {
        val albumId = path.removePrefix("/api/albums/").trim('/')
        if (albumId.isBlank()) {
            throw IllegalArgumentException("缺少相册编号")
        }
        val detail = resolveAlbumDetail(albumId)
        return serializeDetail(detail)
    }

    private fun handleFavorites(path: String, method: String): JSONObject {
        val albumId = path.removePrefix("/api/favorites/").trim('/')
        val index = getIndex(false)
        require(index.albumMap.containsKey(albumId)) { "未找到相册" }
        val state = loadState()
        when (method.uppercase(Locale.ROOT)) {
            "PUT" -> state.favorites.add(albumId)
            "DELETE" -> state.favorites.remove(albumId)
            else -> throw IllegalArgumentException("不支持的操作")
        }
        saveState(state)
        return serializeState(index, state)
    }

    private fun handleCollections(method: String, body: String): JSONObject {
        if (method.uppercase(Locale.ROOT) != "POST") {
            throw IllegalArgumentException("不支持的操作")
        }
        val payload = runCatching { JSONObject(body) }.getOrDefault(JSONObject())
        val name = cleanText(payload.optString("name"))
        require(name.length >= 2) { "分类名称至少 2 个字" }
        val state = loadState()
        state.collections += CollectionState(
            id = "collection-${sha1("$name-${System.currentTimeMillis()}").take(8)}",
            name = name,
            itemIds = mutableListOf()
        )
        saveState(state)
        return serializeState(getIndex(false), state)
    }

    private fun handleCollectionRoutes(path: String, method: String, body: String): JSONObject {
        val parts = path.removePrefix("/api/collections/").split("/").filter { it.isNotBlank() }
        if (parts.isEmpty()) {
            throw IllegalArgumentException("缺少分类编号")
        }
        val state = loadState()
        val collection = state.collections.find { it.id == parts[0] }
            ?: throw IllegalArgumentException("分类不存在")
        when {
            parts.size == 1 && method.equals("PUT", true) -> {
                val payload = runCatching { JSONObject(body) }.getOrDefault(JSONObject())
                val name = cleanText(payload.optString("name"))
                require(name.length >= 2) { "分类名称至少 2 个字" }
                val updated = state.collections.indexOfFirst { it.id == collection.id }
                state.collections[updated] = collection.copy(name = name)
            }
            parts.size == 1 && method.equals("DELETE", true) -> {
                state.collections.removeAll { it.id == collection.id }
            }
            parts.size == 3 && parts[1] == "items" && method.equals("PUT", true) -> {
                val albumId = parts[2]
                if (!collection.itemIds.contains(albumId)) {
                    collection.itemIds += albumId
                }
            }
            parts.size == 3 && parts[1] == "items" && method.equals("DELETE", true) -> {
                val albumId = parts[2]
                collection.itemIds.remove(albumId)
            }
            else -> throw IllegalArgumentException("不支持的操作")
        }
        saveState(state)
        return serializeState(getIndex(false), state)
    }

    private fun getIndex(forceRefresh: Boolean): IndexSnapshot {
        val current = memoryIndex
        val now = System.currentTimeMillis()
        if (!forceRefresh && current != null) {
            if (current.albumTotal > 0) {
                if (current.expiresAt < now) {
                    maybeRefreshInBackground()
                }
                return current
            }
        }
        synchronized(indexLock) {
            val again = memoryIndex
            if (!forceRefresh && again != null && again.albumTotal > 0) {
                return again
            }
            val built = buildIndex()
            memoryIndex = built
            persistIndex(built)
            return built
        }
    }

    private fun maybeRefreshInBackground() {
        synchronized(indexLock) {
            val current = memoryIndex ?: return
            if (current.expiresAt > System.currentTimeMillis()) return
            memoryIndex = current.copy(expiresAt = System.currentTimeMillis() + 60_000)
            workExecutor.execute {
                runCatching {
                    val fresh = buildIndex()
                    memoryIndex = fresh
                    persistIndex(fresh)
                }
            }
        }
    }

    private fun buildIndex(): IndexSnapshot {
        val sourceCatalog = buildSources()
        val tasks = mutableListOf<Callable<List<AlbumRecord>>>()
        sourceCatalog.forEach { source ->
            source.listUrls.forEach { url ->
                tasks += Callable {
                    fetchListingPage(source, url)
                }
            }
        }
        val futures: List<Future<List<AlbumRecord>>> = workExecutor.invokeAll(tasks, 24, TimeUnit.SECONDS)
        val albums = mutableListOf<AlbumRecord>()
        futures.forEach { future ->
            val result = runCatching { future.get() }.getOrNull() ?: emptyList()
            albums += result
        }
        val merged = mergeAlbums(albums)
        val sourceStats = sourceCatalog.map { source ->
            SourceStat(
                id = source.id,
                name = source.name,
                category = source.category,
                count = merged.count { it.sourceId == source.id }
            )
        }
        val generatedAt = SimpleDateFormat("yyyy-MM-dd HH:mm:ss", Locale.getDefault()).format(Date())
        return IndexSnapshot(
            generatedAt = generatedAt,
            albumTotal = merged.size,
            albums = merged,
            albumMap = merged.associateBy { it.id },
            sources = sourceStats,
            categories = merged.map { it.category }.distinct().sorted(),
            expiresAt = System.currentTimeMillis() + INDEX_TTL_MS
        )
    }

    private fun fetchListingPage(source: SourceSpec, pageUrl: String): List<AlbumRecord> {
        return runCatching {
            val document = fetchDocument(pageUrl, source.referer)
            if (source.kind == "board") {
                listOf(parseBoardPage(pageUrl, document, source))
            } else {
                parseListingPage(pageUrl, document, source)
            }
        }.getOrElse { emptyList() }
    }

    private fun resolveAlbumDetail(albumId: String): AlbumRecord {
        val cached = detailCache[albumId]
        if (cached != null && cached.expiresAt > System.currentTimeMillis()) {
            return cached.detail
        }
        val index = getIndex(false)
        val base = index.albumMap[albumId] ?: throw IllegalArgumentException("未找到相册")
        val detail = if (base.imagesRaw.isNotEmpty()) {
            base
        } else {
            val source = buildSources().firstOrNull { it.id == base.sourceId }
                ?: throw IllegalArgumentException("未找到来源")
            val document = fetchDocument(base.detailUrl, source.referer)
            parseDetailPage(base.detailUrl, document, source, base)
        }
        detailCache[albumId] = DetailCacheEntry(
            expiresAt = System.currentTimeMillis() + DETAIL_TTL_MS,
            detail = detail
        )
        return detail
    }

    private fun parseListingPage(pageUrl: String, document: Document, source: SourceSpec): List<AlbumRecord> {
        val albums = mutableListOf<AlbumRecord>()
        val seen = linkedSetOf<String>()
        document.select("a[href]").forEach { anchor ->
            val href = absoluteUrl(pageUrl, anchor.attr("href"))
            if (!DETAIL_PATTERN.containsMatchIn(href)) return@forEach
            if (!seen.add(href)) return@forEach

            val title = cleanText(
                anchor.attr("title")
                    .ifBlank { anchor.selectFirst("img")?.attr("alt").orEmpty() }
                    .ifBlank { anchor.text() }
            )
            if (title.length < 4) return@forEach

            val summary = cleanupSummary(
                cleanText(
                    anchor.closest("li")?.selectFirst("p")?.text()
                        ?: anchor.closest("article")?.selectFirst("p")?.text()
                        ?: anchor.parent()?.selectFirst("p")?.text()
                        ?: ""
                ),
                title
            )
            val cover = extractListingCover(anchor, pageUrl)
            albums += AlbumRecord(
                id = makeAlbumId(source.id, href),
                sourceId = source.id,
                sourceName = source.name,
                category = source.category,
                title = title,
                summary = summary,
                tags = dedupeStrings(listOf("情头", source.name)),
                detailUrl = href,
                remoteCover = cover,
                imageCount = 0,
                publishedAt = extractDate(anchor.parents().text()),
                referer = source.referer
            )
        }
        return albums
    }

    private fun parseBoardPage(pageUrl: String, document: Document, source: SourceSpec): AlbumRecord {
        val title = cleanText(
            document.selectFirst("h1")?.text()
                ?: metaValue(document, "og:title")
                ?: document.title()
        ).ifBlank { source.name }
        val images = dedupeStrings(
            document.select("img").mapNotNull { image ->
                val url = absoluteUrl(
                    pageUrl,
                    image.attr("data-src").ifBlank {
                        image.attr("data-original").ifBlank { image.attr("src") }
                    }
                )
                url.takeIf(::usableImage)
            }
        ).take(120)
        return AlbumRecord(
            id = makeAlbumId(source.id, pageUrl),
            sourceId = source.id,
            sourceName = source.name,
            category = source.category,
            title = title,
            summary = cleanupSummary(
                metaValue(document, "description").orEmpty().ifBlank {
                    metaValue(document, "og:description").orEmpty()
                },
                title
            ),
            tags = dedupeStrings(listOf("情头", "专辑", source.name, title)).take(8),
            detailUrl = pageUrl,
            remoteCover = images.firstOrNull()
                ?: absoluteUrl(pageUrl, metaValue(document, "og:image").orEmpty()),
            imageCount = images.size,
            publishedAt = extractDate(document.text()),
            referer = source.referer,
            imagesRaw = images
        )
    }

    private fun parseDetailPage(
        pageUrl: String,
        document: Document,
        source: SourceSpec,
        base: AlbumRecord
    ): AlbumRecord {
        if (source.kind == "board") {
            return parseBoardPage(pageUrl, document, source).copy(id = base.id)
        }
        val title = cleanText(
            document.selectFirst("h1")?.text()
                ?: metaValue(document, "og:title")
                ?: document.title()
        ).ifBlank { base.title }
        val summary = cleanupSummary(
            metaValue(document, "description").orEmpty().ifBlank {
                metaValue(document, "og:description").orEmpty()
            },
            title
        )
        val images = when (source.detailMode) {
            "itouxiang" -> extractItouxiangImages(document, pageUrl, title)
            "tp52" -> extract52tpImages(document, pageUrl)
            "tuxiangyan" -> extractTuxiangyanImages(document, pageUrl)
            else -> emptyList()
        }.ifEmpty {
            dedupeStrings(
                document.select("img").mapNotNull { image ->
                    val url = absoluteUrl(
                        pageUrl,
                        image.attr("data-src").ifBlank {
                            image.attr("data-original").ifBlank { image.attr("src") }
                        }
                    )
                    url.takeIf(::usableImage)
                }
            )
        }.take(MAX_DETAIL_IMAGES)
        val tags = dedupeStrings(
            listOf("情头", source.name) +
                document.select("a[href*=qinglv],a[href*=tag]").map { cleanText(it.text()) }
        ).take(10)
        return base.copy(
            title = title,
            summary = summary,
            tags = tags,
            remoteCover = images.firstOrNull().orEmpty().ifBlank { base.remoteCover },
            imageCount = images.size,
            publishedAt = extractDate(document.text()).ifBlank { base.publishedAt },
            imagesRaw = images
        )
    }

    private fun filterAlbums(
        index: IndexSnapshot,
        state: UserState,
        query: String,
        sourceId: String,
        category: String,
        view: String,
        collectionId: String,
        sort: String
    ): List<AlbumRecord> {
        val normalizedQuery = query.trim().lowercase(Locale.ROOT)
        val targetCollection = state.collections.find { it.id == collectionId }
        val filtered = index.albums.filter { album ->
            if (sourceId != "all" && album.sourceId != sourceId) return@filter false
            if (category != "all" && album.category != category) return@filter false
            if (view == "favorites" && !state.favorites.contains(album.id)) return@filter false
            if (view == "collection" && (targetCollection == null || !targetCollection.itemIds.contains(album.id))) {
                return@filter false
            }
            if (normalizedQuery.isBlank()) return@filter true
            val haystack = buildString {
                append(album.title)
                append(' ')
                append(album.summary)
                append(' ')
                append(album.sourceName)
                append(' ')
                append(album.category)
                append(' ')
                append(album.tags.joinToString(" "))
            }.lowercase(Locale.ROOT)
            haystack.contains(normalizedQuery)
        }.toMutableList()
        when (sort) {
            "title" -> filtered.sortBy { it.title }
            "source" -> filtered.sortWith(compareBy<AlbumRecord> { it.sourceName }.thenBy { it.title })
            else -> filtered.sortWith(compareByDescending<AlbumRecord> { it.publishedAt }.thenByDescending { it.title })
        }
        return filtered
    }

    private fun mergeAlbums(albums: List<AlbumRecord>): List<AlbumRecord> {
        val merged = linkedMapOf<String, AlbumRecord>()
        albums.forEach { album ->
            val current = merged[album.id]
            if (current == null) {
                merged[album.id] = album
            } else {
                merged[album.id] = current.copy(
                    summary = current.summary.ifBlank { album.summary },
                    remoteCover = current.remoteCover.ifBlank { album.remoteCover },
                    publishedAt = current.publishedAt.ifBlank { album.publishedAt },
                    tags = dedupeStrings(current.tags + album.tags)
                )
            }
        }
        return merged.values.sortedWith(
            compareByDescending<AlbumRecord> { it.publishedAt }.thenByDescending { it.title }
        )
    }

    private fun loadState(): UserState {
        val favoritesArray = JSONArray(prefs.getString(KEY_FAVORITES, "[]") ?: "[]")
        val favorites = linkedSetOf<String>()
        for (index in 0 until favoritesArray.length()) {
            favorites += favoritesArray.optString(index)
        }

        val collectionsArray = JSONArray(prefs.getString(KEY_COLLECTIONS, "[]") ?: "[]")
        val collections = mutableListOf<CollectionState>()
        for (index in 0 until collectionsArray.length()) {
            val item = collectionsArray.optJSONObject(index) ?: continue
            val idsArray = item.optJSONArray("item_ids") ?: JSONArray()
            val ids = mutableListOf<String>()
            for (idIndex in 0 until idsArray.length()) {
                ids += idsArray.optString(idIndex)
            }
            collections += CollectionState(
                id = item.optString("id"),
                name = item.optString("name"),
                itemIds = ids
            )
        }
        return UserState(favorites = favorites, collections = collections)
    }

    private fun saveState(state: UserState) {
        val favorites = JSONArray().apply { state.favorites.forEach { put(it) } }
        val collections = JSONArray().apply {
            state.collections.forEach { collection ->
                put(
                    JSONObject()
                        .put("id", collection.id)
                        .put("name", collection.name)
                        .put("item_ids", JSONArray().apply { collection.itemIds.forEach { put(it) } })
                )
            }
        }
        prefs.edit()
            .putString(KEY_FAVORITES, favorites.toString())
            .putString(KEY_COLLECTIONS, collections.toString())
            .apply()
    }

    private fun serializeState(index: IndexSnapshot, state: UserState): JSONObject {
        val validIds = index.albumMap.keys
        val favorites = JSONArray().apply {
            state.favorites.filter { validIds.contains(it) }.forEach { put(it) }
        }
        val collections = JSONArray().apply {
            state.collections.forEach { collection ->
                val itemIds = collection.itemIds.filter { validIds.contains(it) }
                put(
                    JSONObject()
                        .put("id", collection.id)
                        .put("name", collection.name)
                        .put("item_ids", JSONArray().apply { itemIds.forEach { put(it) } })
                        .put("count", itemIds.size)
                )
            }
        }
        return JSONObject()
            .put("favorites", favorites)
            .put("collections", collections)
    }

    private fun serializeAlbum(album: AlbumRecord): JSONObject {
        return JSONObject()
            .put("id", album.id)
            .put("source_id", album.sourceId)
            .put("source_name", album.sourceName)
            .put("title", album.title)
            .put("summary", album.summary)
            .put("category", album.category)
            .put("tags", JSONArray(album.tags))
            .put("detail_url", album.detailUrl)
            .put("cover_url", if (album.remoteCover.isBlank()) "" else buildProxyUrl(album.remoteCover, album.referer))
            .put("image_count", album.imageCount)
            .put("published_at", album.publishedAt)
    }

    private fun serializeDetail(detail: AlbumRecord): JSONObject {
        val payload = serializeAlbum(detail)
        payload.put(
            "images",
            JSONArray().apply {
                detail.imagesRaw.forEachIndexed { index, imageUrl ->
                    val ext = guessExtension(imageUrl)
                    put(
                        JSONObject()
                            .put("url", buildProxyUrl(imageUrl, detail.referer))
                            .put("filename", "${detail.title}-${index + 1}$ext")
                    )
                }
            }
        )
        payload.put("summary", detail.summary)
        payload.put("tags", JSONArray(detail.tags))
        payload.put("image_count", detail.imagesRaw.size)
        return payload
    }

    private fun buildSources(): List<SourceSpec> {
        val tuxiangyanPaths = listOf(
            "/touxiang/qinglv/",
            "/touxiang/qinglv/zuihuo/",
            "/touxiang/qinglv/haokan/",
            "/touxiang/qinglv/zhenren/",
            "/touxiang/qinglv/douyin/",
            "/touxiang/qinglv/shouhui/",
            "/touxiang/qinglv/duyiwuer/",
            "/touxiang/qinglv/beiying/",
            "/touxiang/qinglv/chaozhuai/",
            "/touxiang/qinglv/weimei/",
            "/touxiang/qinglv/xiaoqingxin/",
            "/touxiang/qinglv/feizhuliu/",
            "/touxiang/qinglv/keai/",
            "/touxiang/qinglv/oumei/",
            "/touxiang/qinglv/heibai/",
            "/touxiang/qinglv/daizi/",
            "/touxiang/qinglv/gaoxiao/",
            "/touxiang/qinglv/gufeng/",
            "/touxiang/qinglv/yinanyinv/",
            "/touxiang/qinglv/mengwa/",
            "/touxiang/qinglv/gexing/",
            "/touxiang/qinglv/gaoling/",
            "/touxiang/qinglv/shishang/",
            "/touxiang/qinglv/yijing/",
            "/touxiang/qinglv/fugu/",
            "/touxiang/dongman/qinglv/"
        )
        return listOf(
            SourceSpec(
                id = "itouxiang",
                name = "爱头像",
                category = "情侣头像",
                kind = "album_site",
                baseUrl = "https://www.itouxiang.com",
                referer = "https://www.itouxiang.com/",
                detailMode = "itouxiang",
                listUrls = listOf("https://www.itouxiang.com/touxiang/qinglv/") +
                    (2..24).map { "https://www.itouxiang.com/touxiang/qinglv/list_${it}.html" }
            ),
            SourceSpec(
                id = "tp52",
                name = "52图片网",
                category = "情侣头像",
                kind = "album_site",
                baseUrl = "https://www.52tp.cn",
                referer = "https://www.52tp.cn/",
                detailMode = "tp52",
                listUrls = listOf("https://www.52tp.cn/touxiang/qinglv/") +
                    (2..18).map { "https://www.52tp.cn/touxiang/qinglv/list_${it}.html" }
            ),
            SourceSpec(
                id = "tuxiangyan",
                name = "头像研",
                category = "情侣头像",
                kind = "album_site",
                baseUrl = "https://www.tuxiangyan.com",
                referer = "https://www.tuxiangyan.com/",
                detailMode = "tuxiangyan",
                listUrls = tuxiangyanPaths.map { "https://www.tuxiangyan.com$it" }
            ),
            SourceSpec(
                id = "duitang",
                name = "堆糖专辑",
                category = "情侣专辑",
                kind = "board",
                baseUrl = "https://www.duitang.com",
                referer = "https://www.duitang.com/",
                detailMode = "board",
                listUrls = listOf("https://www.duitang.com/album/?id=83107393")
            ),
            SourceSpec(
                id = "huaban",
                name = "花瓣画板",
                category = "情侣专辑",
                kind = "board",
                baseUrl = "https://huaban.com",
                referer = "https://huaban.com/",
                detailMode = "board",
                listUrls = listOf("https://huaban.com/boards/95408126")
            )
        )
    }

    private fun fetchDocument(url: String, referer: String): Document {
        return Jsoup.connect(url)
            .userAgent(userAgent)
            .referrer(referer.ifBlank { APP_REFERER })
            .timeout(12_000)
            .followRedirects(true)
            .ignoreContentType(true)
            .get()
    }

    private fun fetchBytes(url: String, referer: String): ByteArray {
        val connection = openConnection(url, referer)
        return try {
            connection.inputStream.use { it.readBytes() }
        } finally {
            connection.disconnect()
        }
    }

    private fun openConnection(url: String, referer: String): HttpURLConnection {
        val connection = (URL(url).openConnection() as HttpURLConnection).apply {
            connectTimeout = 12_000
            readTimeout = 18_000
            instanceFollowRedirects = true
            requestMethod = "GET"
            setRequestProperty("User-Agent", userAgent)
            setRequestProperty("Accept-Language", "zh-CN,zh;q=0.9,en;q=0.8")
            setRequestProperty("Referer", referer.ifBlank { APP_REFERER })
        }
        connection.connect()
        return connection
    }

    private fun saveWithMediaStore(bytes: ByteArray, filename: String): Uri? {
        val mimeType = guessMime(filename)
        val values = ContentValues().apply {
            put(MediaStore.Images.Media.DISPLAY_NAME, filename)
            put(MediaStore.Images.Media.MIME_TYPE, mimeType)
            put(MediaStore.Images.Media.RELATIVE_PATH, "${Environment.DIRECTORY_PICTURES}/QingTou")
            put(MediaStore.Images.Media.IS_PENDING, 1)
        }
        val resolver = context.contentResolver
        val uri = resolver.insert(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, values) ?: return null
        return runCatching {
            resolver.openOutputStream(uri)?.use { it.write(bytes) }
            values.clear()
            values.put(MediaStore.Images.Media.IS_PENDING, 0)
            resolver.update(uri, values, null, null)
            uri
        }.getOrNull()
    }

    private fun saveLegacy(bytes: ByteArray, filename: String): Uri? {
        val picturesDir = Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_PICTURES)
        val targetDir = File(picturesDir, "QingTou")
        if (!targetDir.exists()) {
            targetDir.mkdirs()
        }
        val targetFile = File(targetDir, filename)
        FileOutputStream(targetFile).use { it.write(bytes) }
        var scannedUri: Uri? = null
        MediaScannerConnection.scanFile(
            context,
            arrayOf(targetFile.absolutePath),
            arrayOf(guessMime(filename))
        ) { _, uri ->
            scannedUri = uri
        }
        return scannedUri ?: Uri.fromFile(targetFile)
    }

    private fun loadDiskIndex(): IndexSnapshot? {
        if (!cacheFile.exists()) return null
        return runCatching {
            val root = JSONObject(cacheFile.readText(Charsets.UTF_8))
            val albumsArray = root.optJSONArray("albums") ?: JSONArray()
            val albums = mutableListOf<AlbumRecord>()
            for (index in 0 until albumsArray.length()) {
                val item = albumsArray.optJSONObject(index) ?: continue
                albums += albumFromJson(item)
            }
            IndexSnapshot(
                generatedAt = root.optString("generated_at"),
                albumTotal = root.optInt("album_total", albums.size),
                albums = albums,
                albumMap = albums.associateBy { it.id },
                sources = buildSourceStats(root.optJSONArray("sources")),
                categories = buildStringList(root.optJSONArray("categories")),
                expiresAt = root.optLong("expires_at", 0L)
            )
        }.getOrNull()
    }

    private fun persistIndex(snapshot: IndexSnapshot) {
        val root = JSONObject()
            .put("generated_at", snapshot.generatedAt)
            .put("album_total", snapshot.albumTotal)
            .put("expires_at", snapshot.expiresAt)
            .put("categories", JSONArray(snapshot.categories))
            .put(
                "sources",
                JSONArray().apply {
                    snapshot.sources.forEach { source ->
                        put(
                            JSONObject()
                                .put("id", source.id)
                                .put("name", source.name)
                                .put("category", source.category)
                                .put("count", source.count)
                        )
                    }
                }
            )
            .put(
                "albums",
                JSONArray().apply {
                    snapshot.albums.forEach { album ->
                        put(
                            JSONObject()
                                .put("id", album.id)
                                .put("source_id", album.sourceId)
                                .put("source_name", album.sourceName)
                                .put("category", album.category)
                                .put("title", album.title)
                                .put("summary", album.summary)
                                .put("tags", JSONArray(album.tags))
                                .put("detail_url", album.detailUrl)
                                .put("remote_cover", album.remoteCover)
                                .put("image_count", album.imageCount)
                                .put("published_at", album.publishedAt)
                                .put("referer", album.referer)
                                .put("images_raw", JSONArray(album.imagesRaw))
                        )
                    }
                }
            )
        cacheFile.parentFile?.mkdirs()
        cacheFile.writeText(root.toString(), Charsets.UTF_8)
    }

    private fun buildSourceStats(array: JSONArray?): List<SourceStat> {
        if (array == null) return emptyList()
        val result = mutableListOf<SourceStat>()
        for (index in 0 until array.length()) {
            val item = array.optJSONObject(index) ?: continue
            result += SourceStat(
                id = item.optString("id"),
                name = item.optString("name"),
                category = item.optString("category"),
                count = item.optInt("count")
            )
        }
        return result
    }

    private fun buildStringList(array: JSONArray?): List<String> {
        if (array == null) return emptyList()
        val result = mutableListOf<String>()
        for (index in 0 until array.length()) {
            result += array.optString(index)
        }
        return result
    }

    private fun albumFromJson(item: JSONObject): AlbumRecord {
        val tagsArray = item.optJSONArray("tags") ?: JSONArray()
        val tags = mutableListOf<String>()
        for (index in 0 until tagsArray.length()) {
            tags += tagsArray.optString(index)
        }
        val imagesArray = item.optJSONArray("images_raw") ?: JSONArray()
        val images = mutableListOf<String>()
        for (index in 0 until imagesArray.length()) {
            images += imagesArray.optString(index)
        }
        return AlbumRecord(
            id = item.optString("id"),
            sourceId = item.optString("source_id"),
            sourceName = item.optString("source_name"),
            category = item.optString("category"),
            title = item.optString("title"),
            summary = item.optString("summary"),
            tags = tags,
            detailUrl = item.optString("detail_url"),
            remoteCover = item.optString("remote_cover"),
            imageCount = item.optInt("image_count"),
            publishedAt = item.optString("published_at"),
            referer = item.optString("referer"),
            imagesRaw = images
        )
    }

    private fun extractListingCover(anchor: Element, pageUrl: String): String {
        val image = anchor.selectFirst("img") ?: return ""
        val cover = absoluteUrl(
            pageUrl,
            image.attr("data-original").ifBlank {
                image.attr("data-src").ifBlank { image.attr("src") }
            }
        )
        return cover.takeIf(::usableImage).orEmpty()
    }

    private fun extractItouxiangImages(document: Document, pageUrl: String, title: String): List<String> {
        val titleKey = normalizedText(title).take(10)
        val images = mutableListOf<String>()
        var started = false
        document.select("img").forEach { image ->
            val url = absoluteUrl(
                pageUrl,
                image.attr("data-src").ifBlank {
                    image.attr("data-original").ifBlank { image.attr("src") }
                }
            )
            if (!usableImage(url)) return@forEach
            val alt = cleanText(image.attr("alt"))
            val altKey = normalizedText(alt)
            if (altKey.isNotBlank() && titleKey.isNotBlank() && altKey.contains(titleKey)) {
                started = true
                images += url
                return@forEach
            }
            if (started) {
                if (alt.isNotBlank() && !altKey.contains(titleKey)) return@forEach
                images += url
            }
        }
        return dedupeStrings(images)
    }

    private fun extract52tpImages(document: Document, pageUrl: String): List<String> {
        val images = mutableListOf<String>()
        var started = false
        document.select("img").forEach { image ->
            val url = absoluteUrl(pageUrl, image.attr("src"))
            if (!usableImage(url)) return@forEach
            val alt = cleanText(image.attr("alt").ifBlank { image.attr("title") })
            if (alt.contains("[图") && alt.contains("]")) {
                started = true
                images += url
                return@forEach
            }
            if (started && alt.isBlank()) {
                images += url
            }
        }
        return dedupeStrings(images)
    }

    private fun extractTuxiangyanImages(document: Document, pageUrl: String): List<String> {
        val images = mutableListOf<String>()
        var started = false
        document.select("img").forEach { image ->
            val url = absoluteUrl(
                pageUrl,
                image.attr("data-src").ifBlank { image.attr("src") }
            )
            if (!url.contains("img.tuxiangyan.com/uploads/allimg/")) return@forEach
            if (!usableImage(url)) return@forEach
            val alt = cleanText(image.attr("alt"))
            val title = cleanText(image.attr("title"))
            if (!started && alt.isBlank() && title.isBlank()) {
                started = true
            }
            if (started) {
                images += url
            }
        }
        return dedupeStrings(images)
    }

    private fun metaValue(document: Document, key: String): String? {
        return document.selectFirst("meta[property=\"$key\"]")?.attr("content")
            ?: document.selectFirst("meta[name=\"$key\"]")?.attr("content")
    }

    private fun resolveDownloadTarget(rawUrl: String): Pair<String, String> {
        val uri = runCatching { Uri.parse(rawUrl) }.getOrNull()
        if (uri != null && uri.host == APP_HOST && uri.path == "/api/image") {
            val remoteUrl = uri.getQueryParameter("url").orEmpty()
            val referer = uri.getQueryParameter("referer").orEmpty().ifBlank { APP_REFERER }
            if (remoteUrl.isNotBlank()) {
                return remoteUrl to referer
            }
        }
        val decoded = runCatching { URLDecoder.decode(rawUrl, "UTF-8") }.getOrDefault(rawUrl)
        return decoded to APP_REFERER
    }

    private fun buildProxyUrl(url: String, referer: String): String {
        val encoded = Uri.encode(url)
        val refererQuery = if (referer.isBlank()) "" else "&referer=${Uri.encode(referer)}"
        return "/api/image?url=$encoded$refererQuery"
    }

    private fun makeAlbumId(sourceId: String, detailUrl: String): String {
        return "$sourceId-${sha1("$sourceId:$detailUrl").take(16)}"
    }

    private fun sha1(value: String): String {
        return MessageDigest.getInstance("SHA-1")
            .digest(value.toByteArray(Charsets.UTF_8))
            .joinToString("") { "%02x".format(it) }
    }

    private fun sanitizeFilename(name: String): String {
        return name.replace(Regex("[\\\\/:*?\"<>|]"), "_")
    }

    private fun cleanText(value: String?): String {
        return value.orEmpty().replace(Regex("\\s+"), " ").trim(' ', '\n', '\r', '\t', '-', '|', '_')
    }

    private fun normalizedText(value: String?): String {
        return cleanText(value).replace(" ", "").lowercase(Locale.ROOT)
    }

    private fun cleanupSummary(summary: String, title: String): String {
        val cleaned = cleanText(summary)
        if (cleaned.isBlank()) return ""
        return if (normalizedText(cleaned) == normalizedText(title)) "" else cleaned
    }

    private fun extractDate(text: String): String {
        val match = DATE_PATTERN.find(text) ?: return ""
        return match.value.replace("年", "-").replace("月", "-").replace("日", "")
    }

    private fun absoluteUrl(baseUrl: String, value: String?): String {
        val target = value.orEmpty()
        if (target.isBlank()) return ""
        if (target.startsWith("//")) return "https:$target"
        return URL(URL(baseUrl), target).toString()
    }

    private fun usableImage(url: String): Boolean {
        if (url.isBlank()) return false
        val lowered = url.lowercase(Locale.ROOT)
        if (lowered.startsWith("data:")) return false
        if (listOf("logo", "avatar", "icon", "sprite", "lazy.gif", "placeholder").any(lowered::contains)) {
            return false
        }
        if (listOf("img.itouxiang.com", "p.ssl.qhimg.com", "img.tuxiangyan.com", "hbimg.huabanimg.com").any(lowered::contains)) {
            return true
        }
        return IMAGE_PATTERN.containsMatchIn(lowered)
    }

    private fun dedupeStrings(values: List<String>): List<String> {
        val result = mutableListOf<String>()
        val seen = linkedSetOf<String>()
        values.forEach { value ->
            val normalized = cleanText(value)
            if (normalized.isBlank() || !seen.add(normalized)) return@forEach
            result += normalized
        }
        return result
    }

    private fun guessExtension(url: String): String {
        val lowered = url.lowercase(Locale.ROOT)
        val match = Regex("\\.(jpg|jpeg|png|webp|gif|bmp)(?:$|\\?)").find(lowered)
        return if (match == null) ".jpg" else ".${match.groupValues[1]}"
    }

    private fun guessMime(filenameOrUrl: String): String {
        return when (guessExtension(filenameOrUrl)) {
            ".png" -> "image/png"
            ".webp" -> "image/webp"
            ".gif" -> "image/gif"
            ".bmp" -> "image/bmp"
            else -> "image/jpeg"
        }
    }

    companion object {
        private const val APP_HOST = "app.local"
        private const val APP_REFERER = "https://www.itouxiang.com/"
        private const val DEFAULT_PAGE_SIZE = 36
        private const val MAX_PAGE_SIZE = 120
        private const val MAX_DETAIL_IMAGES = 80
        private const val INDEX_TTL_MS = 6 * 60 * 60 * 1000L
        private const val DETAIL_TTL_MS = 30 * 60 * 1000L
        private const val KEY_FAVORITES = "favorites_json"
        private const val KEY_COLLECTIONS = "collections_json"
        private const val KEY_LAST_URI = "last_download_uri"
        private val DETAIL_PATTERN = Regex("/touxiang/\\d+\\.html$")
        private val IMAGE_PATTERN = Regex("\\.(jpg|jpeg|png|webp|gif|bmp)(?:$|\\?)")
        private val DATE_PATTERN = Regex("(20\\d{2}[-./年]\\d{1,2}[-./月]\\d{1,2})")
    }
}
