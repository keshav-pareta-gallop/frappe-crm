<template>
  <Tooltip v-if="visible" :text="tooltip">
    <Badge
      theme="red"
      variant="subtle"
      size="sm"
      class="shrink-0 whitespace-nowrap"
      :label="label"
      data-testid="overdue-badge"
    />
  </Tooltip>
</template>

<script setup>
import { formatDate } from '@/utils'
import { formatOverdue } from '@/utils/overdue'
import { useOverdue } from '@/composables/useOverdue'
import { Badge, Tooltip } from 'frappe-ui'
import { computed } from 'vue'

const props = defineProps({
  // { due_date, status, assigned_to }
  task: { type: Object, required: true },
  // optional "now" (system timezone, YYYY-MM-DD HH:mm:ss); defaults to now
  now: { type: String, default: '' },
})

const { showOverdue, systemNow } = useOverdue()

const currentNow = computed(() => props.now || systemNow())

const visible = computed(() => showOverdue(props.task, currentNow.value))

const label = computed(
  () =>
    `${__('Overdue')} · ${formatOverdue(props.task.due_date, currentNow.value)}`,
)

const tooltip = computed(() =>
  __('Due {0}', [
    formatDate(props.task.due_date, 'ddd, MMM D, YYYY | hh:mm a'),
  ]),
)
</script>
