<script setup lang="ts">
import { computed } from 'vue'
import { useData, useRoute } from 'vitepress'

// Production (main) is served at /, development (develop) at /dev/; see docs.yml.
const channels = [
  { name: 'Production', base: '/' },
  { name: 'Development', base: '/dev/' },
]

// 'bar': the desktop nav bar. 'screen': a row in the mobile menu, styled like Appearance.
const props = withDefaults(defineProps<{ variant?: 'bar' | 'screen' }>(), { variant: 'bar' })

const { site } = useData()
const route = useRoute()

// The same page on the other channel. A page that only exists on develop shows the 404 page.
const page = computed(() => route.path.slice(site.value.base.length))
</script>

<template>
  <div v-if="props.variant === 'screen'" class="channel-row">
    <p class="text" id="channel-switch-label">Version</p>
    <div class="channel-switch" role="group" aria-labelledby="channel-switch-label">
      <a
        v-for="channel in channels"
        :key="channel.base"
        :href="channel.base + page"
        target="_self"
        :class="{ active: channel.base === site.base }"
        :aria-current="channel.base === site.base ? 'page' : undefined"
      >{{ channel.name }}</a>
    </div>
  </div>
  <div v-else class="channel-switch bar" role="group" aria-label="Documentation version">
    <!-- target="_self": a full page load, as the other channel is a separate site -->
    <a
      v-for="channel in channels"
      :key="channel.base"
      :href="channel.base + page"
      target="_self"
      :class="{ active: channel.base === site.base }"
      :aria-current="channel.base === site.base ? 'page' : undefined"
    >{{ channel.name }}</a>
  </div>
</template>

<style scoped>
.channel-switch {
  display: inline-flex;
  border: 1px solid var(--vp-c-divider);
  border-radius: 8px;
  padding: 2px;
  font-size: 13px;
  font-weight: 500;
  white-space: nowrap;
}
.channel-switch a {
  padding: 2px 10px;
  border-radius: 6px;
  color: var(--vp-c-text-2);
  text-decoration: none;
  transition: color 0.2s, background-color 0.2s;
}
.channel-switch a:hover {
  color: var(--vp-c-text-1);
}
.channel-switch a.active {
  background-color: var(--vp-c-default-soft);
  color: var(--vp-c-text-1);
}
.channel-switch.bar {
  margin-left: 16px;
}
/* Below 768px the hamburger menu takes over; the switch lives there instead. */
@media (max-width: 767px) {
  .channel-switch.bar {
    display: none;
  }
}
.channel-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-top: 8px;
  border-radius: 8px;
  padding: 12px 14px 12px 16px;
  background-color: var(--vp-c-bg-soft);
}
.channel-row .text {
  margin: 0;
  line-height: 24px;
  font-size: 12px;
  font-weight: 500;
  color: var(--vp-c-text-2);
}
.channel-row .channel-switch {
  font-size: 12px;
}
</style>
