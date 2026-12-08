<script setup lang="ts">
/**
 * Copy-to-clipboard for the install commands.
 *
 * This is the one place on the site that genuinely needs JavaScript: the
 * clipboard API has no declarative equivalent. It is mounted with `client:idle`
 * so it never delays rendering, and it degrades to plain selectable text when
 * the API is unavailable.
 */
import { ref } from 'vue';

const props = defineProps<{
  text: string;
  label: string;
  copiedLabel: string;
}>();

const copied = ref(false);
const failed = ref(false);
let resetTimer: ReturnType<typeof setTimeout> | undefined;

async function copy(): Promise<void> {
  try {
    await navigator.clipboard.writeText(props.text);
    copied.value = true;
    failed.value = false;
  } catch {
    // Clipboard access can be denied (insecure context, permissions policy).
    // Say so instead of pretending the copy worked.
    failed.value = true;
    copied.value = false;
  }

  clearTimeout(resetTimer);
  resetTimer = setTimeout(() => {
    copied.value = false;
    failed.value = false;
  }, 2000);
}
</script>

<template>
  <button
    type="button"
    class="code-block__copy"
    :data-copied="copied ? 'true' : 'false'"
    @click="copy"
  >
    {{ copied ? copiedLabel : failed ? 'Press Ctrl+C' : label }}
  </button>
</template>
