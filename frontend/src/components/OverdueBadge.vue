<template>
  <Tooltip
    v-if="overdue"
    :text="__('Due {0}', [formatDate(dueDate, 'ddd, MMM D, YYYY | hh:mm a')])"
  >
    <Badge
      data-testid="overdue-badge"
      theme="red"
      variant="subtle"
      size="sm"
      :label="label"
    />
  </Tooltip>
</template>

<script>
import { ref } from 'vue'

// One clock shared by every badge, so labels stay current without a timer per badge
const now = ref(new Date())
let timer = null
let users = 0

function startClock() {
  if (users++ === 0) {
    now.value = new Date()
    timer = setInterval(() => (now.value = new Date()), 60 * 1000)
  }
}

function stopClock() {
  if (--users === 0) clearInterval(timer)
}
</script>

<script setup>
import { formatDate } from '@/utils'
import { formatOverdueLabel, isOverdue } from '@/utils/overdue'
import { Badge, Tooltip, dayjsLocal } from 'frappe-ui'
import { computed, onMounted, onBeforeUnmount } from 'vue'

const props = defineProps({
  dueDate: { type: [String, Date], default: null },
  status: { type: String, default: '' },
})

// Due dates come in the system timezone; compare them as real instants
const due = computed(() =>
  props.dueDate ? dayjsLocal(props.dueDate).toDate() : null,
)

const overdue = computed(() =>
  isOverdue({ due_date: due.value, status: props.status }, now.value),
)

const label = computed(() => formatOverdueLabel(due.value, now.value))

onMounted(startClock)
onBeforeUnmount(stopClock)
</script>
