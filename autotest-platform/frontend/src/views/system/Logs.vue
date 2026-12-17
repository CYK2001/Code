<template>
  <div class="page">
    <div class="page-head"><h2>系统日志</h2></div>
    <div class="page-card">
      <el-tabs v-model="tab" @tab-change="onTab">
        <el-tab-pane label="登录日志" name="login" />
        <el-tab-pane label="操作日志" name="operation" />
      </el-tabs>
      <div class="toolbar">
        <el-input v-model="filters.keyword" placeholder="姓名 / 用户名 / IP / 操作对象 / 动作" clearable style="width: 240px" @keyup.enter="search" />
        <el-select v-if="tab === 'login'" v-model="filters.success" placeholder="登录结果" clearable style="width: 120px">
          <el-option label="成功" value="1" /><el-option label="失败" value="0" />
        </el-select>
        <el-date-picker v-model="dateRange" type="daterange" value-format="YYYY-MM-DD" start-placeholder="开始日期" end-placeholder="结束日期" style="width: 230px" />
        <el-button type="primary" @click="search">查询</el-button>
        <el-button @click="reset">重置</el-button>
      </div>

      <el-table border v-if="tab === 'login'" :data="list" v-loading="loading" size="small">
        <el-table-column prop="id" label="ID" width="70" />
        <el-table-column label="姓名" min-width="110">
          <template #default="{ row }">{{ row.name || row.username }}</template>
        </el-table-column>
        <el-table-column prop="ip" label="IP 地址" min-width="130" />
        <el-table-column label="结果" width="80">
          <template #default="{ row }"><el-tag :type="row.success ? 'success' : 'danger'" size="small">{{ row.success ? '成功' : '失败' }}</el-tag></template>
        </el-table-column>
        <el-table-column prop="message" label="说明" min-width="220" />
        <el-table-column label="时间" width="170"><template #default="{ row }">{{ fmt(row.created_at) }}</template></el-table-column>
      </el-table>

      <el-table border v-else :data="list" v-loading="loading" size="small">
        <el-table-column prop="id" label="ID" width="70" />
        <el-table-column label="操作人" min-width="100">
          <template #default="{ row }">{{ row.name || row.username }}</template>
        </el-table-column>
        <el-table-column prop="module" label="模块" min-width="100" />
        <el-table-column prop="action" label="动作" min-width="120" />
        <el-table-column prop="target" label="对象" min-width="170" show-overflow-tooltip />
        <el-table-column prop="detail" label="详情" min-width="240" show-overflow-tooltip />
        <el-table-column prop="ip" label="IP" min-width="120" />
        <el-table-column label="时间" width="170"><template #default="{ row }">{{ fmt(row.created_at) }}</template></el-table-column>
      </el-table>

      <div class="pager">
        <el-pagination background layout="total, sizes, prev, pager, next" :total="total" v-model:current-page="page"
                       v-model:page-size="pageSize" :page-sizes="[10, 20, 50]" @current-change="load" @size-change="search" />
      </div>
    </div>
  </div>
</template>

<script setup>
import { reactive, ref, onMounted } from 'vue'
import { api } from '../../api'

const tab = ref('login')
const loading = ref(false)
const list = ref([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(10)
const filters = reactive({ keyword: '', success: '' })
const dateRange = ref(null)

function fmt(t) { return t ? String(t).replace('T', ' ').slice(0, 19) : '' }

async function load() {
  loading.value = true
  try {
    const url = tab.value === 'login' ? '/logs/login-logs' : '/logs/operation-logs'
    const params = { page: page.value, page_size: pageSize.value, keyword: filters.keyword }
    if (tab.value === 'login' && filters.success !== '') params.success = filters.success
    if (dateRange.value && dateRange.value.length === 2) {
      params.date_from = dateRange.value[0]; params.date_to = dateRange.value[1]
    }
    const data = await api.get(url, params)
    list.value = data.results
    total.value = data.count
  } finally { loading.value = false }
}
function search() { page.value = 1; load() }
function reset() { filters.keyword = ''; filters.success = ''; dateRange.value = null; search() }
function onTab() { filters.success = ''; search() }
onMounted(load)
</script>
