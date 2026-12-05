<script setup>
import { computed, ref } from 'vue'

const props = defineProps({
  puzzle: { type: Object, required: true },
  busy: { type: Boolean, default: false }
})
const emit = defineEmits(['solve'])
const offset = ref(0)
let dragging = false
const pieceStyle = computed(() => ({
  left: `${100 * offset.value / props.puzzle.width}%`,
  top: `${100 * props.puzzle.top / props.puzzle.height}%`,
  width: `${100 * props.puzzle.piece_size / props.puzzle.width}%`
}))

function finishDrag() {
  if (dragging) emit('solve', offset.value)
  dragging = false
}

function useKeyboard(event) {
  dragging = false
  if (event.key === 'Enter') {
    event.preventDefault()
    emit('solve', offset.value)
  }
}
</script>

<template>
  <div class="slider-puzzle" role="group" aria-label="滑块拼图">
    <div class="slider-image">
      <img
        class="slider-background"
        :src="puzzle.background"
        :width="puzzle.width"
        :height="puzzle.height"
        alt=""
        draggable="false"
      />
      <img class="slider-piece" :src="puzzle.piece" :style="pieceStyle" alt="" draggable="false" />
    </div>
    <input
      v-model.number="offset"
      class="captcha-range"
      type="range"
      min="0"
      :max="puzzle.width - puzzle.piece_size"
      :disabled="busy"
      aria-label="拖动滑块对齐拼图，键盘可用方向键调整并按回车验证"
      @pointerdown="dragging = true"
      @pointercancel="dragging = false"
      @keydown="useKeyboard"
      @change="finishDrag"
    />
  </div>
</template>

<style scoped>
.slider-image {
  position: relative;
  overflow: hidden;
  border-radius: 10px;
  user-select: none;
}
.slider-background { display: block; width: 100%; height: auto; }
.slider-piece {
  position: absolute;
  filter: drop-shadow(0 1px 2px #0009);
  pointer-events: none;
}
.captcha-range {
  appearance: none;
  display: block;
  box-sizing: border-box;
  width: 100%;
  height: 48px;
  margin: 12px 0 0;
  border: 1px solid var(--finlend-border);
  border-radius: 10px;
  background: var(--finlend-tint);
  cursor: grab;
  touch-action: none;
}
.captcha-range:active { cursor: grabbing; }
.captcha-range:disabled { opacity: 0.6; cursor: wait; }
.captcha-range::-webkit-slider-thumb {
  appearance: none;
  width: 44px;
  height: 44px;
  border: 5px solid var(--finlend-primary);
  border-radius: 8px;
  background: #fff;
}
.captcha-range::-moz-range-thumb {
  box-sizing: border-box;
  width: 44px;
  height: 44px;
  border: 5px solid var(--finlend-primary);
  border-radius: 8px;
  background: #fff;
}
</style>
