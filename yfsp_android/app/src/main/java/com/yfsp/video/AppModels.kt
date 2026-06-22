package com.yfsp.video

import android.os.Parcelable
import kotlinx.parcelize.Parcelize

@Parcelize
data class VideoItem(
    val title: String,
    val coverUrl: String,
    val summary: String,
    val playKey: String,
    val badge: String,
    val episodeCount: Int = 1,
    val episodes: List<EpisodeItem> = emptyList(),
) : Parcelable

@Parcelize
data class EpisodeItem(
    val name: String,
    val playKey: String,
) : Parcelable
