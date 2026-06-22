package com.yfsp.video

import java.util.UUID
import java.util.concurrent.ConcurrentHashMap

object PlaybackStore {

    private val items = ConcurrentHashMap<String, VideoItem>()

    fun put(item: VideoItem): String {
        val token = UUID.randomUUID().toString()
        items[token] = item
        return token
    }

    fun take(token: String): VideoItem? {
        return items.remove(token)
    }
}
