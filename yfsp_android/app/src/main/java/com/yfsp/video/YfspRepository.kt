package com.yfsp.video

import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONArray
import org.json.JSONObject
import java.net.URLEncoder
import java.util.concurrent.TimeUnit

class YfspRepository {

    private val client = OkHttpClient.Builder()
        .connectTimeout(12, TimeUnit.SECONDS)
        .readTimeout(20, TimeUnit.SECONDS)
        .build()

    private val headers = mapOf(
        "User-Agent" to "Mozilla/5.0 (Linux; Android 14)",
        "Referer" to "https://www.yfsp.tv/",
        "Origin" to "https://www.yfsp.tv",
    )

    fun loadHome(): List<VideoItem> {
        val json = getJson("https://upload.yfsp.tv/api/home/GetSubList")
        val info = json.optJSONObject("data")
            ?.optJSONArray("info")
            ?.optJSONObject(0) ?: return emptyList()

        val merged = mutableListOf<VideoItem>()
        appendHomeItems(info.optJSONArray("hotList"), merged, "Home")

        val subList = info.optJSONObject("subList")
        subList?.keys()?.forEach { key ->
            appendHomeItems(subList.optJSONArray(key), merged, key)
        }

        return merged.distinctBy { it.playKey }.take(80)
    }

    fun search(keyword: String): List<VideoItem> {
        val encoded = URLEncoder.encode(keyword, Charsets.UTF_8.name())
        val url = "https://rankv21.yfsp.tv/v3/list/briefsearch?cinema=1&tags=$encoded&page=1&size=30&orderby=0&desc=0"
        val json = getJson(url)
        val result = json.optJSONObject("data")
            ?.optJSONArray("info")
            ?.optJSONObject(0)
            ?.optJSONArray("result") ?: return emptyList()

        return buildList {
            for (index in 0 until result.length()) {
                val item = result.optJSONObject(index) ?: continue
                val title = item.optString("title").trim()
                val playList = item.optJSONObject("languagesPlayList")?.optJSONArray("playList")
                val firstEpisode = playList?.optJSONObject(0) ?: continue
                val playKey = firstEpisode.optString("key")
                if (title.isEmpty() || playKey.isEmpty()) continue

                val episodes = buildEpisodes(playList)
                val score = item.optString("score")
                val summaryParts = mutableListOf<String>()
                addIfNotBlank(summaryParts, item.optString("cid"))
                addIfNotBlank(summaryParts, item.optString("regional"))
                addIfNotBlank(summaryParts, item.optString("lang"))
                if (score.isNotBlank()) {
                    summaryParts += "Score $score"
                }

                add(
                    VideoItem(
                        title = title,
                        coverUrl = item.optString("imgPath"),
                        summary = summaryParts.joinToString(" / "),
                        playKey = playKey,
                        badge = item.optString("atypeName").ifBlank { "Search" },
                        episodeCount = episodes.size.coerceAtLeast(1),
                        episodes = episodes,
                    )
                )
            }
        }
    }

    fun loadPlaylist(playKey: String): Pair<String, List<String>> {
        val request = Request.Builder()
            .url("https://upload.yfsp.tv/api/video/MasterPlayList?id=$playKey")
            .applyHeaders()
            .build()

        client.newCall(request).execute().use { response ->
            if (!response.isSuccessful) error("playlist request failed: ${response.code}")
            val text = response.body?.string().orEmpty()
            val urls = text.lines()
                .map { it.trim() }
                .filter { line -> line.startsWith("http://") || line.startsWith("https://") }
            return urls.lastOrNull().orEmpty() to urls
        }
    }

    private fun appendHomeItems(items: JSONArray?, output: MutableList<VideoItem>, badge: String) {
        if (items == null) return

        for (index in 0 until items.length()) {
            val item = items.optJSONObject(index) ?: continue
            val title = item.optString("title").trim()
            val playUrl = item.optString("playurl")
            val playKey = item.optString("key")
                .ifBlank { item.optJSONObject("params")?.optString("v").orEmpty() }
                .ifBlank { extractKeyFromPlayUrl(playUrl) }
            if (title.isEmpty() || playKey.isEmpty()) continue

            val summaryParts = mutableListOf<String>()
            addIfNotBlank(summaryParts, item.optString("lastseconds"))
            val views = item.optString("views")
            if (views.isNotBlank()) {
                summaryParts += "$views views"
            }

            output += VideoItem(
                title = title,
                coverUrl = item.optString("image"),
                summary = summaryParts.joinToString(" / "),
                playKey = playKey,
                badge = badge,
                episodes = listOf(EpisodeItem(name = "Play", playKey = playKey)),
            )
        }
    }

    private fun buildEpisodes(playList: JSONArray?): List<EpisodeItem> {
        if (playList == null) return emptyList()
        return buildList {
            for (index in 0 until playList.length()) {
                val episode = playList.optJSONObject(index) ?: continue
                val key = episode.optString("key")
                if (key.isBlank()) continue
                add(
                    EpisodeItem(
                        name = episode.optString("name").ifBlank { "${index + 1}" },
                        playKey = key,
                    )
                )
            }
        }
    }

    private fun extractKeyFromPlayUrl(playUrl: String): String {
        return playUrl.substringAfter("id=", "")
            .substringBefore("&")
            .ifBlank { "" }
    }

    private fun getJson(url: String): JSONObject {
        val request = Request.Builder()
            .url(url)
            .applyHeaders()
            .build()
        client.newCall(request).execute().use { response ->
            if (!response.isSuccessful) error("request failed: ${response.code}")
            return JSONObject(response.body?.string().orEmpty())
        }
    }

    private fun Request.Builder.applyHeaders(): Request.Builder {
        headers.forEach { (key, value) -> header(key, value) }
        return this
    }

    private fun addIfNotBlank(target: MutableList<String>, value: String?) {
        if (!value.isNullOrBlank()) {
            target += value
        }
    }
}
