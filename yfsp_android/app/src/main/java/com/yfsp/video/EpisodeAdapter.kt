package com.yfsp.video

import android.graphics.drawable.GradientDrawable
import android.view.LayoutInflater
import android.view.ViewGroup
import androidx.core.content.ContextCompat
import androidx.recyclerview.widget.RecyclerView
import com.yfsp.video.databinding.ItemEpisodeBinding

class EpisodeAdapter(
    private val onClick: (Int) -> Unit,
) : RecyclerView.Adapter<EpisodeAdapter.EpisodeViewHolder>() {

    private val items = mutableListOf<EpisodeItem>()
    private var selectedIndex = 0

    fun submitList(newItems: List<EpisodeItem>, selected: Int) {
        items.clear()
        items.addAll(newItems)
        selectedIndex = selected
        notifyDataSetChanged()
    }

    fun updateSelected(index: Int) {
        selectedIndex = index
        notifyDataSetChanged()
    }

    override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): EpisodeViewHolder {
        val binding = ItemEpisodeBinding.inflate(LayoutInflater.from(parent.context), parent, false)
        return EpisodeViewHolder(binding, onClick)
    }

    override fun onBindViewHolder(holder: EpisodeViewHolder, position: Int) {
        holder.bind(items[position], position == selectedIndex, position)
    }

    override fun getItemCount(): Int = items.size

    class EpisodeViewHolder(
        private val binding: ItemEpisodeBinding,
        private val onClick: (Int) -> Unit,
    ) : RecyclerView.ViewHolder(binding.root) {

        fun bind(item: EpisodeItem, selected: Boolean, index: Int) {
            binding.episodeButton.text = item.name

            val drawable = binding.episodeButton.background.mutate() as? GradientDrawable
            if (selected) {
                drawable?.setColor(ContextCompat.getColor(binding.root.context, R.color.yfsp_primary))
                drawable?.setStroke(0, 0)
                binding.episodeButton.setTextColor(ContextCompat.getColor(binding.root.context, android.R.color.white))
            } else {
                drawable?.setColor(ContextCompat.getColor(binding.root.context, R.color.yfsp_chip))
                drawable?.setStroke(1, ContextCompat.getColor(binding.root.context, R.color.yfsp_border))
                binding.episodeButton.setTextColor(ContextCompat.getColor(binding.root.context, R.color.yfsp_text))
            }

            binding.root.setOnClickListener { onClick(index) }
        }
    }
}
