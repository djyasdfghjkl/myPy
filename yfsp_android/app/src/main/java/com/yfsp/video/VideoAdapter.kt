package com.yfsp.video

import android.view.LayoutInflater
import android.view.ViewGroup
import androidx.core.view.isVisible
import androidx.recyclerview.widget.RecyclerView
import coil.load
import com.yfsp.video.databinding.ItemVideoBinding

class VideoAdapter(
    private val onClick: (VideoItem) -> Unit,
) : RecyclerView.Adapter<VideoAdapter.VideoViewHolder>() {

    private val items = mutableListOf<VideoItem>()

    fun submitList(newItems: List<VideoItem>) {
        items.clear()
        items.addAll(newItems)
        notifyDataSetChanged()
    }

    override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): VideoViewHolder {
        val binding = ItemVideoBinding.inflate(LayoutInflater.from(parent.context), parent, false)
        return VideoViewHolder(binding, onClick)
    }

    override fun onBindViewHolder(holder: VideoViewHolder, position: Int) {
        holder.bind(items[position])
    }

    override fun getItemCount(): Int = items.size

    class VideoViewHolder(
        private val binding: ItemVideoBinding,
        private val onClick: (VideoItem) -> Unit,
    ) : RecyclerView.ViewHolder(binding.root) {

        fun bind(item: VideoItem) {
            binding.titleText.text = item.title
            binding.subtitleText.text = item.summary.ifBlank { "点开即可直接播放" }
            binding.badgeText.text = item.badge
            binding.badgeText.isVisible = item.badge.isNotBlank()
            binding.actionText.text = if (item.episodeCount > 1) {
                itemView.context.getString(R.string.episode_count, item.episodeCount)
            } else {
                itemView.context.getString(R.string.play_now)
            }

            binding.posterView.load(item.coverUrl) {
                crossfade(true)
            }

            binding.root.setOnClickListener { onClick(item) }
        }
    }
}
