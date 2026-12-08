<script>
import {backdropDismiss as vBackdropDismiss} from '@platform-ui/backdrop-dismiss.js';
import {vFloatingLayer} from './floatingLayerDirective';
import {useProductArchiveWorkspaceContext} from './ProductArchiveWorkspaceContext_web';
import {Check,Copy,Edit3,GripVertical,Loader2,Package,Plus,RotateCcw,Save,Search,ShieldCheck,Trash2,UserRound,X,ChevronDown,ChevronRight,ChevronUp,Filter,AlertTriangle,ArrowRight,Boxes,Minus,Users,Building2} from "@lucide/vue";
export default {directives:{backdropDismiss:vBackdropDismiss,floatingLayer:vFloatingLayer},components:{Check,Copy,Edit3,GripVertical,Loader2,Package,Plus,RotateCcw,Save,Search,ShieldCheck,Trash2,UserRound,X,ChevronDown,ChevronRight,ChevronUp,Filter,AlertTriangle,ArrowRight,Boxes,Minus,Users,Building2},setup(){return useProductArchiveWorkspaceContext();}};
</script>
<template>
<div v-if="baseBomMaintenanceSettingsVisible" class="min-h-0 flex-1 overflow-hidden p-3">
          <section class="flex h-full min-h-0 flex-col overflow-hidden rounded-md border border-slate-200 bg-white shadow-sm">
            <header class="flex shrink-0 items-center justify-between gap-3 border-b border-slate-100 bg-white px-5 py-3">
              <div class="min-w-0">
                <div class="truncate text-base font-bold text-slate-900">BOM权限</div>
              </div>
              <button
                type="button"
                class="inline-flex h-8 min-w-[82px] items-center justify-center gap-1 rounded-md bg-blue-600 px-3 text-xs font-semibold text-white transition-colors hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-slate-300"
                :disabled="baseBomMaintenanceSettingsSaving || baseBomMaintenanceSettingsLoading || !baseBomMaintenanceDirty"
                @click="saveBaseBomMaintenanceSettings"
              >
                <Loader2 v-if="baseBomMaintenanceSettingsSaving" class="h-3.5 w-3.5 animate-spin" />
                <span>{{ baseBomMaintenanceSaveButtonText }}</span>
              </button>
            </header>

            <div v-if="baseBomMaintenanceSettingsLoading" class="flex min-h-0 flex-1 items-center justify-center bg-slate-50 text-sm font-medium text-slate-400">
              BOM权限加载中...
            </div>
            <div v-else class="min-h-0 flex-1 overflow-auto bg-slate-50">
              <div class="grid h-full min-h-[520px] min-w-[1120px] grid-cols-[240px_390px_minmax(490px,1fr)] overflow-hidden">
                <aside class="flex min-h-0 flex-col border-r border-slate-200 bg-white">
                  <header class="shrink-0 border-b border-slate-100 px-4 py-3">
                    <div class="text-sm font-bold text-slate-900">权限选择</div>
                  </header>
                  <div class="min-h-0 flex-1 space-y-2 overflow-auto p-3">
                    <button
                      v-for="permission in baseBomPermissionCards"
                      :key="permission.key"
                      type="button"
                      class="w-full rounded-md border px-3 py-3 text-left transition-colors"
                      :class="selectedBaseBomPermissionKey === permission.key ? 'border-blue-300 bg-blue-50 text-blue-700 shadow-sm' : 'border-slate-200 bg-white text-slate-700 hover:border-blue-200 hover:bg-slate-50'"
                      @click="selectBaseBomPermission(permission.key)"
                    >
                      <div class="flex items-center justify-between gap-2">
                        <div class="flex min-w-0 items-center gap-2">
                          <ShieldCheck v-if="permission.key === 'administrator'" class="h-4 w-4 shrink-0" />
                          <UserRound v-else class="h-4 w-4 shrink-0" />
                          <span class="truncate text-sm font-bold">{{ permission.label }}</span>
                        </div>
                        <span class="shrink-0 rounded bg-white px-1.5 py-0.5 text-[11px] font-bold text-slate-500">{{ permission.memberCount }} 人</span>
                      </div>
                      <div class="mt-2 text-xs font-medium leading-5 text-slate-500">{{ permission.description }}</div>
                      <div class="mt-1 text-[11px] font-medium text-slate-400">配置来源 {{ permission.sourceCount }}</div>
                    </button>
                  </div>
                </aside>

                <section class="flex min-h-0 flex-col border-r border-slate-200 bg-slate-50/60">
                  <header class="flex shrink-0 items-center justify-between border-b border-slate-100 bg-white px-4 py-3">
                    <div class="min-w-0">
                      <div class="text-sm font-bold text-slate-900">人员配置</div>
                      <div class="mt-0.5 truncate text-xs font-medium text-slate-400">{{ selectedBaseBomPermission.label }}</div>
                    </div>
                  </header>
                  <div class="min-h-0 flex-1 overflow-auto bg-white">
                    <section
                      v-for="section in BOM_GROUP_SCOPE_SECTIONS"
                      :key="`base-bom-permission-${selectedBaseBomPermissionKey}-${section.key}`"
                      class="border-b border-slate-100"
                    >
                      <header class="flex items-center justify-between bg-slate-50 px-3 py-2.5">
                        <div class="flex items-center gap-2 text-sm font-bold text-slate-800">
                          <component :is="section.icon" class="h-4 w-4 text-slate-500" />
                          <span>{{ section.label }}</span>
                        </div>
                        <button
                          type="button"
                          class="inline-flex h-7 items-center gap-1 rounded-md bg-blue-600 px-2.5 text-xs font-semibold text-white transition-colors hover:bg-blue-700"
                          @click="openBaseBomMaintenanceSourcePicker(section.key)"
                        >
                          <Plus class="h-3.5 w-3.5" />添加
                        </button>
                      </header>
                      <div class="min-h-[74px] px-3 py-3">
                        <div v-if="baseBomMaintenanceScopeItems(section.key).length" class="flex flex-wrap gap-2">
                          <span
                            v-for="item in baseBomMaintenanceScopeItems(section.key)"
                            :key="`base-bom-permission-${selectedBaseBomPermissionKey}-${section.key}-${item.id}`"
                            class="inline-flex min-h-8 max-w-full items-center gap-2 rounded-md border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs font-semibold text-slate-700"
                          >
                            <span class="truncate">{{ baseBomMaintenanceScopeLabel(section.key, item) }}</span>
                            <span
                              v-if="section.key === 'departments' && productPermissionScopeItemIncludesSubDepartments(item)"
                              class="shrink-0 rounded-sm border border-amber-300 bg-amber-100 px-1.5 py-0.5 text-[11px] font-semibold leading-none text-amber-700"
                            >含下级</span>
                            <button
                              type="button"
                              class="inline-flex h-4 w-4 shrink-0 items-center justify-center rounded-sm text-slate-400 hover:bg-red-50 hover:text-red-500"
                              title="移除配置来源"
                              @click="removeBaseBomMaintenanceScope(section.key, item)"
                            >
                              <X class="h-3 w-3" />
                            </button>
                          </span>
                        </div>
                        <div v-else class="py-2 text-sm font-medium text-slate-400">{{ section.empty }}</div>
                      </div>
                    </section>

                    <section v-if="baseBomMaintenanceExcludedMemberRows.length" class="border-b border-slate-100">
                      <header class="bg-slate-50 px-3 py-2.5 text-sm font-bold text-slate-800">已排除人员</header>
                      <div class="flex flex-wrap gap-2 px-3 py-3">
                        <span
                          v-for="member in baseBomMaintenanceExcludedMemberRows"
                          :key="`excluded-${selectedBaseBomPermissionKey}-${member.id}`"
                          class="inline-flex min-h-8 max-w-full items-center gap-2 rounded-md border border-slate-200 bg-slate-100 px-2.5 py-1 text-xs font-semibold text-slate-400 line-through"
                        >
                          <span class="truncate">{{ member.name }}</span>
                          <button
                            type="button"
                            class="inline-flex h-5 w-5 shrink-0 items-center justify-center rounded text-blue-600 hover:bg-blue-50"
                            title="恢复人员"
                            @click="restoreBaseBomMaintenanceMember(member)"
                          >
                            <RotateCcw class="h-3.5 w-3.5" />
                          </button>
                        </span>
                      </div>
                    </section>
                  </div>
                </section>

                <section class="flex min-h-0 min-w-0 flex-col overflow-hidden bg-white">
                  <header class="flex shrink-0 items-center justify-between gap-3 border-b border-slate-100 px-4 py-3">
                    <div class="flex min-w-0 items-center gap-2">
                      <UserRound class="h-4 w-4 text-blue-600" />
                      <div class="min-w-0">
                        <div class="truncate text-sm font-bold text-slate-900">具体人员</div>
                        <div class="mt-0.5 truncate text-xs font-medium text-slate-400">{{ selectedBaseBomPermission.label }}</div>
                      </div>
                    </div>
                    <div class="shrink-0 rounded-md bg-slate-100 px-2 py-1 text-xs font-semibold text-slate-500">{{ baseBomMaintenanceMemberRows.length }} 人</div>
                  </header>
                  <div class="min-h-0 flex-1 overflow-auto bg-white">
                    <table class="w-full min-w-[640px] table-fixed border-collapse text-sm">
                      <colgroup>
                        <col class="w-[190px]" />
                        <col />
                        <col class="w-[118px]" />
                        <col class="w-[72px]" />
                      </colgroup>
                      <thead class="sticky top-0 z-10 bg-slate-50">
                        <tr class="text-xs text-slate-500">
                          <th class="border-b border-slate-200 px-4 py-2 text-left font-semibold">姓名</th>
                          <th class="border-b border-slate-200 px-3 py-2 text-left font-semibold">所在部门</th>
                          <th class="border-b border-slate-200 px-3 py-2 text-center font-semibold">来源</th>
                          <th class="border-b border-slate-200 px-3 py-2 text-center font-semibold">操作</th>
                        </tr>
                      </thead>
                      <tbody>
                        <tr
                          v-for="(member, memberIndex) in baseBomMaintenanceMemberRows"
                          :key="member.id"
                          class="transition-colors hover:bg-blue-50/50"
                          :class="memberIndex % 2 === 1 ? 'bg-slate-50/45' : 'bg-white'"
                        >
                          <td class="border-b border-slate-100 px-4 py-2">
                            <div class="flex min-w-0 items-center gap-3">
                              <span class="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-md bg-blue-50 text-xs font-bold text-blue-700">
                                {{ String(member.name || member.id || '-').slice(0, 1) }}
                              </span>
                              <div class="min-w-0">
                                <div class="truncate text-[14px] font-semibold leading-5 text-slate-900">{{ member.name }}</div>
                                <div class="truncate text-[11px] font-medium text-slate-400">{{ member.id }}</div>
                              </div>
                            </div>
                          </td>
                          <td class="border-b border-slate-100 px-3 py-2">
                            <div class="truncate text-xs font-medium text-slate-600" :title="member.meta">{{ member.meta }}</div>
                          </td>
                          <td class="border-b border-slate-100 px-3 py-2 text-center">
                            <span
                              class="inline-flex h-6 items-center rounded-md border px-2 text-[11px] font-bold"
                              :class="member.sourceLabel === '人员' ? 'border-emerald-200 bg-emerald-50 text-emerald-700' : (member.sourceLabel === '部门' ? 'border-blue-200 bg-blue-50 text-blue-700' : 'border-amber-200 bg-amber-50 text-amber-700')"
                              :title="member.sourceTitle"
                            >{{ member.sourceLabel }}</span>
                          </td>
                          <td class="border-b border-slate-100 px-3 py-2 text-center">
                            <button
                              type="button"
                              class="inline-flex h-7 w-7 items-center justify-center rounded-md text-slate-400 hover:bg-red-50 hover:text-red-600"
                              title="移除人员"
                              @click="removeBaseBomMaintenanceMember(member)"
                            >
                              <X class="h-4 w-4" />
                            </button>
                          </td>
                        </tr>
                        <tr v-if="!baseBomMaintenanceMemberRows.length">
                          <td colspan="4" class="px-3 py-12 text-center text-sm font-medium text-slate-400">暂无人员</td>
                        </tr>
                      </tbody>
                    </table>
                  </div>
                </section>
              </div>
            </div>
          </section>
        </div>
<div v-if="bomGroupSettingsVisible" class="min-h-0 flex-1 overflow-hidden p-3">
          <section class="flex h-full min-h-0 overflow-hidden rounded-md border border-slate-200 bg-white shadow-sm">
            <aside class="flex w-[300px] shrink-0 flex-col border-r border-slate-200 bg-slate-50/80">
              <header class="flex shrink-0 items-center justify-between gap-3 border-b border-slate-100 bg-white px-4 py-3">
                <div class="min-w-0">
                  <div class="truncate text-sm font-bold text-slate-900">BOM部门</div>
                </div>
                <div class="shrink-0 text-xs font-semibold text-slate-400">{{ bomGroupSettings.groups.length }} 个</div>
              </header>
              <div class="min-h-0 flex-1 space-y-2 overflow-auto p-3">
                <div
                  v-for="group in bomGroupSettings.groups"
                  :key="group.id"
                  role="group"
                  class="group flex w-full items-center gap-2 rounded-md border px-3 py-2 text-left transition-colors"
                  :class="selectedBomGroup?.id === group.id ? 'border-blue-200 bg-blue-50 text-blue-700 shadow-sm' : 'border-slate-200 bg-white text-slate-700 hover:border-blue-200 hover:bg-white'"
                  @click="selectBomGroup(group)"
                >
                  <span class="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-md border border-blue-100 bg-blue-50 text-blue-600">
                    <Package class="h-3.5 w-3.5" />
                  </span>
                  <input
                    v-model.trim="group.name"
                    class="block h-7 min-w-0 flex-1 rounded border border-transparent bg-transparent px-1 text-sm font-bold outline-none transition-colors focus:border-blue-300 focus:bg-white focus:ring-2 focus:ring-blue-100"
                    placeholder="BOM部门名称"
                    @click.stop
                    @focus="selectBomGroup(group)"
                    @keydown.enter.prevent="$event.target.blur()"
                  />
                  <span class="shrink-0 rounded border border-slate-200 bg-white px-1.5 py-0.5 text-[11px] font-bold text-slate-500">来源 {{ bomGroupScopeItems(group, 'departments').length + bomGroupScopeItems(group, 'employees').length }}</span>
                  <button
                    type="button"
                    class="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-md text-slate-400 hover:bg-red-50 hover:text-red-600"
                    @click.stop="removeBomGroup(group)"
                  >
                    <Trash2 class="h-3.5 w-3.5" />
                  </button>
                </div>
                <div v-if="!bomGroupSettings.groups.length" class="rounded-md border border-dashed border-slate-200 bg-white px-4 py-10 text-center text-sm font-medium text-slate-400">
                  暂无BOM部门
                </div>
              </div>
              <footer class="shrink-0 border-t border-slate-100 bg-white p-3">
                <form class="flex items-center gap-2" @submit.prevent="addBomGroup">
                  <input
                    v-model.trim="bomGroupDraftName"
                    class="h-9 min-w-0 flex-1 rounded-md border border-slate-200 bg-white px-2.5 text-sm font-medium text-slate-900 outline-none transition-colors placeholder:text-slate-400 focus:border-blue-400 focus:ring-2 focus:ring-blue-100"
                    placeholder="新增BOM部门"
                  />
                  <button
                    type="submit"
                    class="inline-flex h-9 shrink-0 items-center gap-1 rounded-md bg-blue-600 px-3 text-sm font-semibold text-white transition-colors hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-slate-300"
                    :disabled="bomGroupSettingsSaving"
                  >
                    <Plus class="h-3.5 w-3.5" />新增
                  </button>
                </form>
              </footer>
            </aside>

            <section class="flex min-w-0 flex-1 flex-col">
              <header class="flex shrink-0 items-center justify-between gap-3 border-b border-slate-100 bg-white px-5 py-3">
                <div class="min-w-0 flex-1">
                  <input
                    v-if="selectedBomGroup"
                    v-model.trim="selectedBomGroup.name"
                    class="h-9 w-full min-w-0 rounded-md border border-slate-200 bg-white px-3 text-base font-semibold text-slate-950 outline-none transition-colors placeholder:text-slate-400 focus:border-blue-400 focus:ring-2 focus:ring-blue-100"
                    placeholder="BOM部门名称"
                    @keydown.enter.prevent="$event.target.blur()"
                  />
                  <div v-else class="truncate text-base font-medium text-slate-900">选择BOM部门</div>
                </div>
                <button
                  v-if="selectedBomGroup || bomGroupDirty"
                  type="button"
                  class="inline-flex h-8 min-w-[82px] items-center justify-center gap-1 rounded-md bg-blue-600 px-3 text-xs font-semibold text-white transition-colors hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-slate-300"
                  :disabled="bomGroupSettingsSaving || bomGroupSettingsLoading || !bomGroupDirty"
                  @click="saveBomGroupSettings"
                >
                  <Loader2 v-if="bomGroupSettingsSaving" class="h-3.5 w-3.5 animate-spin" />
                  <span>{{ bomGroupSaveButtonText }}</span>
                </button>
              </header>

              <div v-if="bomGroupSettingsLoading" class="flex min-h-0 flex-1 items-center justify-center bg-slate-50 text-sm font-medium text-slate-400">
                BOM分组加载中...
              </div>
              <div v-else-if="selectedBomGroup" class="grid min-h-0 flex-1 grid-cols-[minmax(340px,0.42fr)_minmax(520px,0.58fr)] gap-4 overflow-hidden bg-slate-50 p-4">
                <section class="flex min-h-0 flex-col gap-3 overflow-auto pr-1">
                  <section
                    v-for="section in BOM_GROUP_SCOPE_SECTIONS"
                    :key="section.key"
                    class="overflow-hidden rounded-md border border-slate-200 bg-white shadow-sm"
                  >
                    <header class="flex items-center justify-between border-b border-slate-100 bg-slate-50 px-3 py-2.5">
                      <div class="flex items-center gap-2 text-sm font-bold text-slate-900">
                        <component :is="section.icon" class="h-4 w-4 text-slate-500" />
                        <span>{{ section.label }}</span>
                      </div>
                      <button
                        type="button"
                        class="inline-flex h-7 items-center gap-1 rounded-md bg-blue-600 px-2.5 text-xs font-semibold text-white transition-colors hover:bg-blue-700"
                        @click="openBomGroupSourcePicker(section.key)"
                      >
                        <Plus class="h-3.5 w-3.5" />
                        添加
                      </button>
                    </header>
                    <div class="min-h-[82px] px-3 py-3">
                      <div v-if="bomGroupScopeItems(selectedBomGroup, section.key).length" class="flex flex-wrap gap-2">
                        <span
                          v-for="item in bomGroupScopeItems(selectedBomGroup, section.key)"
                          :key="`${section.key}-${item.id}`"
                          class="inline-flex h-8 max-w-full items-center gap-2 rounded-md border border-slate-200 bg-slate-50 px-2.5 text-xs font-semibold text-slate-700"
                        >
                          <span class="truncate">{{ bomGroupScopeLabel(section.key, item) }}</span>
                          <span
                            v-if="section.key === 'departments' && productPermissionScopeItemIncludesSubDepartments(item)"
                            class="shrink-0 rounded-sm border border-amber-300 bg-amber-100 px-1.5 py-0.5 text-[11px] font-semibold leading-none text-amber-700"
                          >
                            含下级
                          </span>
                          <button
                            type="button"
                            class="inline-flex h-4 w-4 shrink-0 items-center justify-center rounded-sm text-slate-400 hover:bg-red-50 hover:text-red-500"
                            @click="removeBomGroupScope(section.key, item)"
                          >
                            <X class="h-3 w-3" />
                          </button>
                        </span>
                      </div>
                      <div v-else class="py-2 text-sm font-medium text-slate-400">{{ section.empty }}</div>
                    </div>
                  </section>
                </section>

                <section class="flex min-h-0 min-w-0 flex-col overflow-hidden rounded-md border border-slate-200 bg-white shadow-sm">
                  <header class="flex shrink-0 items-center justify-between gap-3 border-b border-slate-100 bg-white px-4 py-3">
                    <div class="flex min-w-0 items-center gap-2">
                      <UserRound class="h-4 w-4 text-blue-600" />
                      <div class="min-w-0">
                        <div class="truncate text-sm font-bold text-slate-900">部门成员</div>
                        <div class="mt-0.5 truncate text-xs font-medium text-slate-400">{{ selectedBomGroup?.name || '-' }}</div>
                      </div>
                    </div>
                    <div class="shrink-0 rounded-md bg-slate-100 px-2 py-1 text-xs font-semibold text-slate-500">成员 {{ bomGroupMemberRows.length }}</div>
                  </header>
                  <div class="min-h-0 flex-1 overflow-auto bg-white">
                    <table class="w-full min-w-[620px] table-fixed border-collapse text-sm">
                      <colgroup>
                        <col class="w-[190px]" />
                        <col />
                        <col class="w-[118px]" />
                      </colgroup>
                      <thead class="sticky top-0 z-10 bg-slate-50">
                        <tr class="text-xs text-slate-500">
                          <th class="border-b border-slate-200 px-4 py-2 text-left font-semibold">姓名</th>
                          <th class="border-b border-slate-200 px-3 py-2 text-left font-semibold">所在部门</th>
                          <th class="border-b border-slate-200 px-3 py-2 text-center font-semibold">来源</th>
                        </tr>
                      </thead>
                      <tbody>
                        <tr
                          v-for="(member, memberIndex) in bomGroupMemberRows"
                          :key="member.id"
                          class="transition-colors hover:bg-blue-50/50"
                          :class="memberIndex % 2 === 1 ? 'bg-slate-50/45' : 'bg-white'"
                        >
                          <td class="border-b border-slate-100 px-4 py-2">
                            <div class="flex min-w-0 items-center gap-3">
                              <span class="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-md bg-blue-50 text-xs font-bold text-blue-700">
                                {{ String(member.name || member.id || '-').slice(0, 1) }}
                              </span>
                              <div class="min-w-0">
                                <div class="truncate text-[14px] font-semibold leading-5 text-slate-900">{{ member.name }}</div>
                                <div class="truncate text-[11px] font-medium text-slate-400">{{ member.id }}</div>
                              </div>
                            </div>
                          </td>
                          <td class="border-b border-slate-100 px-3 py-2">
                            <div class="truncate text-xs font-medium text-slate-600" :title="member.meta">{{ member.meta }}</div>
                          </td>
                          <td class="border-b border-slate-100 px-3 py-2 text-center">
                            <span
                              class="inline-flex h-6 items-center rounded-md border px-2 text-[11px] font-bold"
                              :class="member.sourceLabel === '人员' ? 'border-emerald-200 bg-emerald-50 text-emerald-700' : (member.sourceLabel === '部门' ? 'border-blue-200 bg-blue-50 text-blue-700' : 'border-amber-200 bg-amber-50 text-amber-700')"
                              :title="member.sourceTitle"
                            >
                              {{ member.sourceLabel }}
                            </span>
                          </td>
                        </tr>
                        <tr v-if="!bomGroupMemberRows.length">
                          <td colspan="3" class="px-3 py-12 text-center text-sm font-medium text-slate-400">暂无成员</td>
                        </tr>
                      </tbody>
                    </table>
                  </div>
                </section>
              </div>
              <div v-else class="flex min-h-0 flex-1 items-center justify-center bg-slate-50 text-sm font-medium text-slate-400">请先新增或选择一个BOM部门</div>
            </section>
          </section>
        </div>
</template>
