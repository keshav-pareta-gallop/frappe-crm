<template>
  <div class="h-full w-full">
    <div
      v-if="item.type == 'number_chart'"
      class="flex h-full w-full rounded shadow overflow-hidden cursor-pointer"
      :data-testid="`dashboard-card-${item.name}`"
      @click="onNumberChartClick"
    >
      <Tooltip :text="__(item.data?.tooltip)">
        <NumberChart
          v-if="item.data"
          :key="index"
          class="!items-start"
          :config="item.data"
        />
      </Tooltip>
    </div>
    <div
      v-else-if="item.type == 'spacer'"
      class="rounded bg-surface-base h-full overflow-hidden text-ink-gray-5 flex items-center justify-center"
      :class="editing ? 'border border-dashed border-outline-gray-2' : ''"
    >
      {{ editing ? __('Spacer') : '' }}
    </div>
    <div
      v-else-if="item.type == 'axis_chart'"
      class="h-full w-full rounded-md bg-surface-base shadow"
    >
      <AxisChart v-if="item.data" :config="item.data" />
    </div>
    <div
      v-else-if="item.type == 'donut_chart'"
      class="h-full w-full rounded-md bg-surface-base shadow overflow-hidden"
    >
      <DonutChart v-if="item.data" :config="item.data" />
    </div>
  </div>
</template>
<script setup>
import { AxisChart, DonutChart, NumberChart, Tooltip } from 'frappe-ui'
import { inject, reactive } from 'vue'
import { useRouter } from 'vue-router'

const props = defineProps({
  index: { type: Number, required: true },
  item: { type: Object, required: true },
  editing: { type: Boolean, default: false },
})

const router = useRouter()
const filters = inject('filters', reactive({ period: '', user: '' }))

// "Overdue tasks" opens the Tasks list with the Overdue quick filter for the
// Dashboard's selected user (Tasks.vue forces non-managers to themselves).
function onNumberChartClick() {
  if (props.editing || props.item.name !== 'overdue_tasks') return
  router.push({
    name: 'Tasks',
    params: { viewType: 'list' },
    query: {
      overdue: 1,
      ...(filters.user ? { assigned_to: filters.user } : {}),
    },
  })
}
</script>
