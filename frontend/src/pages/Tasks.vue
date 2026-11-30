<template>
  <LayoutHeader>
    <template #left-header>
      <ViewBreadcrumbs v-model="viewControls" routeName="Tasks" />
    </template>
    <template #right-header>
      <CustomActions
        v-if="tasksListView?.customListActions"
        :actions="tasksListView.customListActions"
      />
      <Button
        data-testid="overdue-toggle"
        variant="subtle"
        :theme="overdueActive ? 'red' : 'gray'"
        :aria-pressed="overdueActive ? 'true' : 'false'"
        @click="toggleOverdue"
      >
        <template #prefix>
          <LucideClock class="size-4" />
        </template>
        {{ __('Overdue') }}
        <span
          v-if="overdueActive && overdueCount !== null"
          class="text-xs opacity-80"
          data-testid="overdue-count"
        >
          · {{ overdueCount }}
        </span>
      </Button>
      <Button
        variant="solid"
        :label="__('Create')"
        iconLeft="plus"
        @click="createTask"
      />
    </template>
  </LayoutHeader>
  <ViewControls
    ref="viewControls"
    v-model="tasks"
    v-model:loadMore="loadMore"
    v-model:resizeColumn="triggerResize"
    v-model:updatedPageCount="updatedPageCount"
    doctype="CRM Task"
    :filters="overdueFilters"
    :options="{
      allowedViews: ['list', 'kanban'],
    }"
  />
  <KanbanView
    v-if="$route.params.viewType == 'kanban' && rows.length"
    v-model="tasks"
    :options="{
      onClick: (row) => showTask(row.name),
      onNewClick: (column) => createTask(column),
    }"
    @update="(data) => viewControls.updateKanbanSettings(data)"
    @loadMore="(columnName) => viewControls.loadMoreKanban(columnName)"
  >
    <template #title="{ titleField, itemName }">
      <div class="flex items-center gap-2">
        <div v-if="titleField === 'status'">
          <TaskStatusIcon :status="getRow(itemName, titleField).label" />
        </div>
        <div v-else-if="titleField === 'priority'">
          <TaskPriorityIcon :priority="getRow(itemName, titleField).label" />
        </div>
        <div v-else-if="titleField === 'assigned_to'">
          <Avatar
            v-if="getRow(itemName, titleField).full_name"
            class="flex items-center"
            :image="getRow(itemName, titleField).user_image"
            :label="getRow(itemName, titleField).full_name"
            size="sm"
          />
        </div>
        <div
          v-if="['modified', 'creation'].includes(titleField)"
          class="truncate text-base"
        >
          <Tooltip :text="getRow(itemName, titleField).label">
            <div>{{ getRow(itemName, titleField).timeAgo }}</div>
          </Tooltip>
        </div>
        <div
          v-else-if="getRow(itemName, titleField).label"
          class="truncate text-base"
        >
          {{ getRow(itemName, titleField).label }}
        </div>
        <div v-else class="text-ink-gray-4">{{ __('No Title') }}</div>
      </div>
    </template>
    <template #fields="{ fieldName, itemName }">
      <div
        v-if="getRow(itemName, fieldName).label"
        class="truncate flex items-center gap-2"
      >
        <div v-if="fieldName === 'status'">
          <TaskStatusIcon
            class="size-3"
            :status="getRow(itemName, fieldName).label"
          />
        </div>
        <div v-else-if="fieldName === 'priority'">
          <TaskPriorityIcon :priority="getRow(itemName, fieldName).label" />
        </div>
        <div v-else-if="fieldName === 'assigned_to'">
          <Avatar
            v-if="getRow(itemName, fieldName).full_name"
            class="flex items-center"
            :image="getRow(itemName, fieldName).user_image"
            :label="getRow(itemName, fieldName).full_name"
            size="sm"
          />
        </div>
        <div
          v-if="['modified', 'creation'].includes(fieldName)"
          class="truncate text-base"
        >
          <Tooltip :text="getRow(itemName, fieldName).label">
            <div>{{ getRow(itemName, fieldName).timeAgo }}</div>
          </Tooltip>
        </div>
        <div
          v-else-if="fieldName == 'due_date'"
          class="flex items-center gap-2 truncate text-base"
        >
          <Tooltip
            :text="
              formatDate(
                getRow(itemName, fieldName).label,
                'ddd, MMM D, YYYY | hh:mm a',
              )
            "
          >
            <div
              class="flex items-center gap-2 truncate"
              :class="{ 'text-ink-red-4': showOverdue(kanbanTask(itemName)) }"
            >
              <CalendarIcon />
              {{
                formatDate(getRow(itemName, fieldName).label, 'D MMM, hh:mm a')
              }}
            </div>
          </Tooltip>
          <OverdueBadge :task="kanbanTask(itemName)" />
        </div>
        <div
          v-else-if="fieldName == 'description'"
          class="truncate text-base max-h-44"
        >
          <!-- content is passed through sanitizeHTML() (DOMPurify) before rendering, so v-html is safe here -->
          <!-- eslint-disable vue/no-v-html -->
          <div
            v-if="getRow(itemName, fieldName).label"
            class="prose-f prose-sm max-w-none flex-1 overflow-hidden"
            v-html="sanitizeHTML(getRow(itemName, fieldName).label)"
          />
          <!-- eslint-enable vue/no-v-html -->
        </div>
        <div v-else class="truncate text-base">
          {{ getRow(itemName, fieldName).label }}
        </div>
      </div>
    </template>
    <template #actions="{ itemName }">
      <div class="flex gap-2 items-center justify-between">
        <div>
          <Button
            v-if="getRow(itemName, 'reference_docname').label"
            class="-ml-2"
            variant="ghost"
            size="sm"
            :label="
              getRow(itemName, 'reference_doctype').label == 'CRM Deal'
                ? __('Deal')
                : __('Lead')
            "
            :iconRight="ArrowUpRightIcon"
            @click.stop="
              redirect(
                getRow(itemName, 'reference_doctype').label,
                getRow(itemName, 'reference_docname').label,
              )
            "
          />
        </div>
        <div class="flex items-center gap-1">
          <OverdueBadge
            v-if="!kanbanShowsDueDate"
            :task="kanbanTask(itemName)"
          />
          <Dropdown
            class="flex items-center gap-2"
            :options="actions(itemName)"
            variant="ghost"
          >
            <Button
              icon="lucide-more-horizontal"
              variant="ghost"
              @click.stop.prevent
            />
          </Dropdown>
        </div>
      </div>
    </template>
  </KanbanView>
  <TasksListView
    v-else-if="tasks.data && rows.length"
    ref="tasksListView"
    v-model="tasks.data.page_length_count"
    v-model:list="tasks"
    :rows="rows"
    :columns="columns"
    :options="{
      showTooltip: false,
      resizeColumn: true,
      rowCount: tasks.data.row_count,
      totalCount: tasks.data.total_count,
    }"
    @loadMore="() => loadMore++"
    @columnWidthUpdated="() => triggerResize++"
    @updatePageCount="(count) => (updatedPageCount = count)"
    @showTask="showTask"
    @applyFilter="(data) => viewControls.applyFilter(data)"
    @applyLikeFilter="(data) => viewControls.applyLikeFilter(data)"
    @likeDoc="(data) => viewControls.likeDoc(data)"
    @selectionsChanged="
      (selections) => viewControls.updateSelections(selections)
    "
  />
  <EmptyState
    v-else-if="tasks.data && !rows.length"
    name="Tasks"
    :icon="Email2Icon"
  />
  <DeleteLinkedDocModal
    v-if="showDeleteTaskModal"
    v-model="showDeleteTaskModal"
    name="Tasks"
    doctype="CRM Task"
    :docname="taskToDelete"
    :reload="() => tasks.reload()"
  />
</template>

<script setup>
import ViewBreadcrumbs from '@/components/ViewBreadcrumbs.vue'
import CustomActions from '@/components/CustomActions.vue'
import ArrowUpRightIcon from '@/components/Icons/ArrowUpRightIcon.vue'
import TaskStatusIcon from '@/components/Icons/TaskStatusIcon.vue'
import TaskPriorityIcon from '@/components/Icons/TaskPriorityIcon.vue'
import Email2Icon from '@/components/Icons/Email2Icon.vue'
import LayoutHeader from '@/components/LayoutHeader.vue'
import ViewControls from '@/components/ViewControls.vue'
import TasksListView from '@/components/ListViews/TasksListView.vue'
import EmptyState from '@/components/ListViews/EmptyState.vue'
import KanbanView from '@/components/Kanban/KanbanView.vue'
import DeleteLinkedDocModal from '@/components/DeleteLinkedDocModal.vue'
import CalendarIcon from '@/components/Icons/CalendarIcon.vue'
import OverdueBadge from '@/components/OverdueBadge.vue'
import LucideClock from '~icons/lucide/clock'
import { useOverdue } from '@/composables/useOverdue'
import {
  buildOverdueFilters,
  isEmptyOverdueFilter,
  CLOSED_TASK_STATUSES,
} from '@/utils/overdue'
import { useDoctypeModal } from '@/composables/doctypeModal'
import { getMeta } from '@/stores/meta'
import { usersStore } from '@/stores/users'
import { formatDate, sanitizeHTML } from '@/utils'
import { timestampCell } from '@/composables/useTimelinePreferences'
import { useOnboarding, useTelemetry } from 'frappe-ui/frappe'
import { Tooltip, Avatar, Dropdown, call } from 'frappe-ui'
import { computed, ref, watch, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'

const { getFormattedPercent, getFormattedFloat, getFormattedCurrency } =
  getMeta('CRM Task')
const { getUser } = usersStore()
const { updateOnboardingStep } = useOnboarding('frappecrm')
const { capture } = useTelemetry()

const router = useRouter()
const route = useRoute()

const tasksListView = ref(null)

// tasks data is loaded in the ViewControls component
const tasks = ref({})
const loadMore = ref(1)
const triggerResize = ref(1)
const updatedPageCount = ref(20)
const viewControls = ref(null)

const showDeleteTaskModal = ref(false)
const taskToDelete = ref(null)

function getRow(name, field) {
  function getValue(value) {
    if (value && typeof value === 'object') {
      return value
    }
    return { label: value }
  }
  return getValue(rows.value?.find((row) => row.name == name)[field])
}

const rows = computed(() => {
  if (!tasks.value?.data?.data) return []

  if (tasks.value.data.view_type === 'kanban') {
    return getKanbanRows(tasks.value.data.data, tasks.value.data.fields)
  }

  return parseRows(tasks.value?.data.data, tasks.value?.data.columns)
})

const columns = computed(() => {
  let _columns = tasks.value?.data?.columns || []

  // Set align right for last column
  if (_columns.length) {
    _columns = _columns.map((col, index) => {
      if (index === _columns.length - 1) {
        return { ...col, align: 'right' }
      }
      return col
    })
  }

  return _columns
})

function getKanbanRows(data, columns) {
  let _rows = []
  data.forEach((column) => {
    column.data?.forEach((row) => {
      _rows.push(row)
    })
  })
  return parseRows(_rows, columns)
}

function parseRows(rows, columns = []) {
  let view_type = tasks.value.data.view_type
  let key = view_type === 'kanban' ? 'fieldname' : 'key'
  let type = view_type === 'kanban' ? 'fieldtype' : 'type'

  return rows.map((task) => {
    let _rows = {}
    tasks.value?.data.rows.forEach((row) => {
      _rows[row] = task[row]

      let fieldType = columns?.find((col) => (col[key] || col.value) == row)?.[
        type
      ]

      if (
        fieldType &&
        ['Date', 'Datetime'].includes(fieldType) &&
        !['modified', 'creation', 'due_date'].includes(row)
      ) {
        _rows[row] = formatDate(task[row], '', true, fieldType == 'Datetime')
      }

      if (fieldType && fieldType == 'Currency') {
        _rows[row] = getFormattedCurrency(row, task)
      }

      if (fieldType && fieldType == 'Float') {
        _rows[row] = getFormattedFloat(row, task)
      }

      if (fieldType && fieldType == 'Percent') {
        _rows[row] = getFormattedPercent(row, task)
      }

      if (['modified', 'creation'].includes(row)) {
        _rows[row] = timestampCell(task[row])
      } else if (row == 'assigned_to') {
        _rows[row] = {
          label: task.assigned_to && getUser(task.assigned_to).full_name,
          ...(task.assigned_to && getUser(task.assigned_to)),
        }
      }
    })
    return _rows
  })
}

const { showModal } = useDoctypeModal()

const taskCallbacks = {
  afterInsert: () => {
    tasks.value.reload()
    updateOnboardingStep('create_first_task')
    capture('task_created')
  },
  afterUpdate: () => {
    tasks.value.reload()
    capture('task_updated')
  },
}

function showTask(name) {
  showModal({
    name,
    doctype: 'CRM Task',
    title: 'Task',
    callbacks: taskCallbacks,
  })
}

function createTask(column) {
  const defaults = { status: 'Backlog', priority: 'Low' }

  if (column?.column?.name) {
    let column_field = tasks.value.params.column_field
    if (column_field) {
      defaults[column_field] = column.column.name
    }
  }

  showModal({
    doctype: 'CRM Task',
    title: 'Task',
    defaults: defaults,
    callbacks: taskCallbacks,
  })
}

function actions(name) {
  return [
    {
      label: __('Edit'),
      icon: 'edit-2',
      onClick: () => showTask(name),
    },
    {
      label: __('Delete'),
      icon: 'trash-2',
      onClick: () => {
        taskToDelete.value = name
        showDeleteTaskModal.value = true
      },
    },
  ]
}

function redirect(doctype, docname) {
  if (!docname) return
  let name = doctype == 'CRM Deal' ? 'Deal' : 'Lead'
  let params = { leadId: docname }
  if (name == 'Deal') {
    params = { dealId: docname }
  }
  router.push({ name: name, params: params })
}

// ?open=<task> opens that task's modal (used by the Reminder notification
// fallback when a task has no lead/deal); other query params are kept.
function openTaskFromURL() {
  const taskName = route.query.open
  if (!taskName) return
  const name = /^\d+$/.test(String(taskName)) ? parseInt(taskName) : taskName
  showTask(name)
  const query = { ...route.query }
  delete query.open
  router.replace({ query })
}

// The notifications panel can navigate here while Tasks is already mounted.
watch(
  () => route.query.open,
  (open) => open && openTaskFromURL(),
)

// ---------------------------------------------------------------------------
// Overdue quick filter + indicators
// ---------------------------------------------------------------------------
const { systemNow, sessionUser, canSeeAllOverdue, showOverdue } = useOverdue()

const overdueActive = computed(() => route.query.overdue == '1')
const overdueNow = ref(systemNow())

// crm.api.doc.get_data (kanban) treats a filter on the column field as "only
// this column", so a status filter would empty every status column. In that
// case the status key is left out and closed columns are cleared below.
const isKanbanByStatus = computed(
  () =>
    route.params.viewType === 'kanban' &&
    (tasks.value?.params?.column_field || 'status') === 'status',
)

function getOverdueFilters(userFilters) {
  const filters = buildOverdueFilters(userFilters, {
    now: overdueNow.value,
    user: sessionUser(),
    isManager: canSeeAllOverdue(),
    assignedTo: route.query.assigned_to || undefined,
  })
  if (isKanbanByStatus.value && !isEmptyOverdueFilter(filters)) {
    const rest = { ...filters }
    delete rest.status
    return rest
  }
  return filters
}

// Sent to crm.api.doc.get_data as default_filters (through ViewControls'
// `filters` prop). buildOverdueFilters already intersects them with the
// user's own ViewControls filters, since default_filters replace those keys.
const overdueFilters = computed(() => {
  if (!overdueActive.value) return {}
  return getOverdueFilters(tasks.value?.params?.filters || {})
})

// Keep the list params in sync with the user's filters *synchronously*:
// ViewControls.updateFilter() sets params.filters then reloads right away,
// so default_filters must already be up to date when that request goes out.
watch(
  () => JSON.stringify(overdueFilters.value),
  () => {
    if (tasks.value?.params) {
      tasks.value.params.default_filters = overdueFilters.value
    }
  },
  { flush: 'sync' },
)

function reloadTasks() {
  if (!tasks.value?.params || !tasks.value.reload) return
  if (tasks.value.loading) tasks.value.abort?.()
  tasks.value.params.default_filters = overdueFilters.value
  tasks.value.reload()
}

watch(
  () => [overdueActive.value, route.query.assigned_to],
  (value, oldValue) => {
    if (value[0] === oldValue?.[0] && value[1] === oldValue?.[1]) return
    overdueNow.value = systemNow()
    reloadTasks()
  },
)

// Status-column kanban: Done/Canceled tasks are never overdue, so empty those
// columns (their status filter couldn't be sent, see isKanbanByStatus).
watch(
  () => tasks.value?.data,
  (data) => {
    if (!overdueActive.value || !isKanbanByStatus.value) return
    if (data?.view_type !== 'kanban') return
    data.data?.forEach((column) => {
      if (!CLOSED_TASK_STATUSES.includes(column.column?.name)) return
      if (!column.data?.length && !column.column.all_count) return
      column.data = []
      column.column.count = 0
      column.column.all_count = 0
    })
  },
  { immediate: true },
)

function toggleOverdue() {
  const query = { ...route.query }
  if (overdueActive.value) {
    delete query.overdue
    delete query.assigned_to
  } else {
    query.overdue = 1
  }
  router.replace({ query })
}

const overdueCount = computed(() => {
  if (!overdueActive.value) return null
  if (isEmptyOverdueFilter(overdueFilters.value)) return 0
  const data = tasks.value?.data
  if (!data) return null
  if (data.view_type === 'kanban') {
    return (data.data || []).reduce(
      (sum, column) => sum + (column.column?.all_count || 0),
      0,
    )
  }
  return data.total_count ?? null
})

const kanbanShowsDueDate = computed(() =>
  (tasks.value?.data?.kanban_fields || []).includes('due_date'),
)

function kanbanTask(itemName) {
  const row = rows.value?.find((r) => r.name == itemName) || {}
  return {
    due_date: row.due_date,
    status: row.status,
    assigned_to: row.assigned_to,
  }
}

onMounted(() => {
  openTaskFromURL()
  // The first get_data request is built before ViewControls has loaded the
  // saved view's filters; re-run it once they're known so the Overdue
  // filter intersects with them.
  if (
    overdueActive.value &&
    JSON.stringify(getOverdueFilters({})) !==
      JSON.stringify(overdueFilters.value)
  ) {
    reloadTasks()
  }
})
</script>
