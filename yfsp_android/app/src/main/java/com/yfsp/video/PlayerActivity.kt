package com.yfsp.video

import android.os.Bundle
import android.view.View
import android.widget.Toast
import androidx.appcompat.app.AppCompatActivity
import androidx.lifecycle.lifecycleScope
import androidx.media3.common.MediaItem
import androidx.media3.common.PlaybackException
import androidx.media3.common.Player
import androidx.media3.exoplayer.ExoPlayer
import androidx.recyclerview.widget.LinearLayoutManager
import com.yfsp.video.databinding.ActivityPlayerBinding
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

class PlayerActivity : AppCompatActivity() {

    private lateinit var binding: ActivityPlayerBinding
    private var player: ExoPlayer? = null
    private val repository = YfspRepository()
    private val episodeAdapter by lazy { EpisodeAdapter(::onEpisodeSelected) }
    private var episodes: List<EpisodeItem> = emptyList()
    private var currentVideo: VideoItem? = null
    private var selectedIndex = 0

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        binding = ActivityPlayerBinding.inflate(layoutInflater)
        setContentView(binding.root)

        val playbackToken = intent.getStringExtra(EXTRA_PLAYBACK_TOKEN).orEmpty()
        currentVideo = PlaybackStore.take(playbackToken)
        episodes = currentVideo?.episodes.orEmpty()
        if (episodes.isEmpty()) {
            val fallbackPlayKey = intent.getStringExtra(EXTRA_PLAY_KEY).orEmpty()
            if (fallbackPlayKey.isNotBlank()) {
                episodes = listOf(EpisodeItem("立即播放", fallbackPlayKey))
            }
        }
        if (episodes.isEmpty()) {
            Toast.makeText(this, "没有可播放的内容", Toast.LENGTH_SHORT).show()
            finish()
            return
        }

        setupPlayer()
        setupEpisodeList()

        binding.playerTitle.text = currentVideo?.title ?: intent.getStringExtra(EXTRA_TITLE).orEmpty()
        binding.playerStatus.text = getString(R.string.loading_text)
        loadAndPlay(episodes.first())
    }

    private fun setupPlayer() {
        player = ExoPlayer.Builder(this).build().also { exoPlayer ->
            binding.playerView.player = exoPlayer
            exoPlayer.addListener(object : Player.Listener {
                override fun onPlayerError(error: PlaybackException) {
                    binding.playerStatus.text = getString(R.string.player_error)
                    Toast.makeText(
                        this@PlayerActivity,
                        error.localizedMessage ?: getString(R.string.player_error),
                        Toast.LENGTH_SHORT,
                    ).show()
                }
            })
        }
    }

    private fun setupEpisodeList() {
        binding.episodeList.layoutManager =
            LinearLayoutManager(this, LinearLayoutManager.HORIZONTAL, false)
        binding.episodeList.adapter = episodeAdapter
        episodeAdapter.submitList(episodes, selectedIndex)
        binding.episodeLabel.visibility = if (episodes.size > 1) View.VISIBLE else View.GONE
        binding.episodeList.visibility = if (episodes.size > 1) View.VISIBLE else View.GONE
    }

    private fun onEpisodeSelected(index: Int) {
        if (index !in episodes.indices || index == selectedIndex) return
        selectedIndex = index
        episodeAdapter.updateSelected(index)
        loadAndPlay(episodes[index])
    }

    private fun loadAndPlay(episode: EpisodeItem) {
        binding.playerStatus.text = "正在加载 ${episode.name}"
        lifecycleScope.launch {
            runCatching {
                withContext(Dispatchers.IO) {
                    repository.loadPlaylist(episode.playKey)
                }
            }.onSuccess { (bestUrl, allUrls) ->
                val url = bestUrl.ifBlank { allUrls.lastOrNull().orEmpty() }
                if (url.isBlank()) {
                    binding.playerStatus.text = getString(R.string.player_error)
                    Toast.makeText(this@PlayerActivity, "没有拿到播放地址", Toast.LENGTH_SHORT).show()
                    return@onSuccess
                }

                player?.apply {
                    stop()
                    clearMediaItems()
                    setMediaItem(MediaItem.fromUri(url))
                    prepare()
                    playWhenReady = true
                }
                binding.playerStatus.text = "当前播放：${episode.name}"
            }.onFailure { error ->
                binding.playerStatus.text = getString(R.string.player_error)
                Toast.makeText(
                    this@PlayerActivity,
                    error.message ?: getString(R.string.player_error),
                    Toast.LENGTH_SHORT,
                ).show()
            }
        }
    }

    override fun onStart() {
        super.onStart()
        player?.playWhenReady = true
    }

    override fun onStop() {
        super.onStop()
        player?.pause()
    }

    override fun onDestroy() {
        binding.playerView.player = null
        player?.release()
        player = null
        super.onDestroy()
    }

    companion object {
        const val EXTRA_TITLE = "extra_title"
        const val EXTRA_PLAY_KEY = "extra_play_key"
        const val EXTRA_PLAYBACK_TOKEN = "extra_playback_token"
    }
}
