package com.yfsp.video

import android.content.Intent
import android.os.Bundle
import android.view.KeyEvent
import android.view.View
import android.view.inputmethod.EditorInfo
import android.widget.Toast
import androidx.appcompat.app.AppCompatActivity
import androidx.lifecycle.lifecycleScope
import androidx.recyclerview.widget.GridLayoutManager
import com.yfsp.video.databinding.ActivityMainBinding
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

class MainActivity : AppCompatActivity() {

    private lateinit var binding: ActivityMainBinding
    private val repository = YfspRepository()
    private val adapter by lazy { VideoAdapter(::openPlayer) }
    private var currentKeyword = ""

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        binding = ActivityMainBinding.inflate(layoutInflater)
        setContentView(binding.root)

        binding.videoList.layoutManager = GridLayoutManager(this, 2)
        binding.videoList.adapter = adapter
        binding.statusText.text = ""

        binding.searchButton.setOnClickListener { runSearch() }
        binding.homeButton.setOnClickListener {
            binding.searchInput.setText("")
            currentKeyword = ""
            loadHome()
        }
        binding.searchInput.setOnEditorActionListener { _, actionId, event ->
            val isSearchAction = actionId == EditorInfo.IME_ACTION_SEARCH
            val isEnter = event?.keyCode == KeyEvent.KEYCODE_ENTER
            if (isSearchAction || isEnter) {
                runSearch()
                true
            } else {
                false
            }
        }

        loadHome()
    }

    private fun loadHome() {
        currentKeyword = ""
        loadData(isHome = true)
    }

    private fun runSearch() {
        val keyword = binding.searchInput.text?.toString()?.trim().orEmpty()
        currentKeyword = keyword
        if (keyword.isBlank()) {
            loadHome()
        } else {
            loadData(isHome = false)
        }
    }

    private fun loadData(isHome: Boolean) {
        binding.loadingBar.visibility = View.VISIBLE
        binding.statusText.text = getString(R.string.loading_text)

        lifecycleScope.launch {
            runCatching {
                withContext(Dispatchers.IO) {
                    if (isHome) repository.loadHome() else repository.search(currentKeyword)
                }
            }.onSuccess { items ->
                binding.loadingBar.visibility = View.GONE
                adapter.submitList(items)
                binding.statusText.text = when {
                    items.isEmpty() -> getString(R.string.empty_text)
                    isHome -> "首页已加载 ${items.size} 条"
                    else -> "搜索“$currentKeyword”找到 ${items.size} 条"
                }
            }.onFailure { error ->
                binding.loadingBar.visibility = View.GONE
                adapter.submitList(emptyList())
                binding.statusText.text = getString(R.string.network_error)
                Toast.makeText(
                    this@MainActivity,
                    error.message ?: getString(R.string.network_error),
                    Toast.LENGTH_SHORT,
                ).show()
            }
        }
    }

    private fun openPlayer(item: VideoItem) {
        val token = PlaybackStore.put(item)
        startActivity(
            Intent(this, PlayerActivity::class.java)
                .putExtra(PlayerActivity.EXTRA_TITLE, item.title)
                .putExtra(PlayerActivity.EXTRA_PLAY_KEY, item.playKey)
                .putExtra(PlayerActivity.EXTRA_PLAYBACK_TOKEN, token)
        )
    }
}
