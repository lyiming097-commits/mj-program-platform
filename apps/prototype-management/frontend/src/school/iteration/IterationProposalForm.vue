<script setup lang="ts">
import type { Version, Proposal, ProposalSlot, Input, Service } from "./contracts";
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { FileUp, FolderOpen, Save } from "@lucide/vue";
import IterationModal from "./IterationModal.vue";
import { selectFolder, selectPrototypeFile } from "@/ui/folder-upload.js";
import type { Folder, Person } from "./contracts";
import { kinds } from "./contracts";
const props = defineProps<{
  service: Service;
  versions: Version[];
  baseVersionId: string;
  proposal?: Proposal | null;
  proposalSlot?: ProposalSlot;
  projectProposals?: Proposal[];
  suspended?: boolean;
  copy?: boolean;
  repositoryEnabled?: boolean;
}>();
const emit = defineEmits<{
  close: [];
  saved: [];
  "dirty-change": [boolean];
  "busy-change": [boolean];
}>();
const initial: Input = {
  requestId: crypto.randomUUID(),
  name: props.proposal
    ? props.proposal.name + (props.copy ? "（副本）" : "")
    : "",
  kind: props.proposal?.kind || "feature",
  baseVersionId: props.proposal && !props.copy ? props.proposal.baseVersionId : props.baseVersionId,
  target: props.proposal?.target || "",
  scope: props.proposal?.scope || "",
  notes: props.proposal?.notes || "",
  ownerId: props.copy ? undefined : props.proposal?.ownerId,
  revision: props.proposal?.revision,
};
const input = ref({ ...initial }),
  folder = ref<Folder | null>(null),
  busy = ref(false),
  error = ref(""),
  conflict = ref(false),
  slotConflictOwner = ref<string>(),
  refreshedSlot = ref<ProposalSlot>(),
  refreshedProposals = ref<Proposal[]>(),
  verification = ref(""),
  checking = ref(false),
  people = ref<Person[]>([]),
  entrySearch = ref(""),
  chooser = ref<HTMLInputElement | null>(null),
  fileChooser = ref<HTMLInputElement | null>(null);
const singleFile = computed(() => folder.value?.sourceType === "file");
const dirty = computed(
  () =>
    JSON.stringify(initial) !== JSON.stringify(input.value) || !!folder.value,
);
const slot = computed(() => refreshedSlot.value ?? props.proposalSlot);
const slotNotice = computed(() => {
  const ownerId = input.value.ownerId || "";
  if (props.proposal && !props.copy && props.proposal.ownerId === ownerId) return "";
  const proposals = refreshedProposals.value ?? props.projectProposals ?? [];
  const mine = proposals.find(proposal => proposal.id === slot.value?.currentProposalId);
  if (!ownerId || ownerId === mine?.ownerId) {
    if (slot.value?.currentProposalId) return `当前用户已有未结束的修改方案${mine ? `「${mine.name}」` : ""}。`;
    if (slot.value?.creationPending) return "当前用户已有构建正在创建修改方案。";
  }
  const occupied = ownerId && proposals.find(proposal => proposal.ownerId === ownerId
    && !["accepted", "archived"].includes(proposal.status));
  if (occupied) return `该负责人已有未结束的修改方案「${occupied.name}」。`;
  return slotConflictOwner.value === ownerId ? "请重新读取方案状态，或选择其他负责人。" : "";
});
async function refreshSlot() {
  checking.value = true;
  try {
    const result = await props.service.workspace();
    refreshedSlot.value = result.proposalSlot;
    refreshedProposals.value = result.proposals;
    slotConflictOwner.value = undefined;
    error.value = "";
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    checking.value = false;
  }
}
watch(() => input.value.ownerId, () => {
  if (slotConflictOwner.value !== undefined) error.value = "";
});
watch(dirty, (v) => emit("dirty-change", v), { flush: "sync" });
watch(busy, (v) => emit("busy-change", v), { flush: "sync" });
const candidates = computed(
  () =>
    folder.value?.candidates.filter((p) =>
      p.toLocaleLowerCase().includes(entrySearch.value.toLocaleLowerCase()),
    ) || [],
);
async function loadPeople() {
  try {
    people.value = (await props.service.members()).candidates || [];
  } catch (e) {
    error.value = (e as Error).message;
  }
}
void loadPeople();
function choose(event: Event, sourceType: "file" | "folder") {
  const target = event.target as HTMLInputElement;
  if (!target.files?.length) return;
  try {
    folder.value = sourceType === "file"
      ? selectPrototypeFile(target.files)
      : selectFolder(target.files);
    entrySearch.value = "";
    error.value = "";
  } catch (e) {
    error.value = (e as Error).message;
  }
  target.value = "";
}
let controller: AbortController | null = null;
async function save() {
  if (busy.value || conflict.value || slotNotice.value || checking.value) return;
  error.value = "";
  if (!input.value.name.trim() || (!input.value.baseVersionId && (!props.proposal || props.copy))) {
    error.value = "请填写方案名称并选择基准版本。";
    return;
  }
  if (!props.repositoryEnabled && (!props.proposal || props.copy) && !folder.value) {
    error.value = "请上传 HTML／HTM 原型文件或静态原型文件夹。";
    return;
  }
  if (folder.value && !folder.value.confirmed) {
    error.value = "请确认 HTML 入口后保存。";
    return;
  }
  busy.value = true;
  controller = new AbortController();
  try {
    await props.service.save(
      input.value,
      folder.value,
      props.copy ? undefined : props.proposal?.id,
      controller.signal,
      props.copy ? props.proposal?.id : undefined,
    );
    emit("saved");
  } catch (e) {
    error.value = (e as Error).message;
    const failure = e as Error & { code?: number; status?: number; businessCode?: string; data?: { code?: string }; uploadUncertain?: boolean };
    if (failure.businessCode === "proposal_slot_occupied" || failure.data?.code === "proposal_slot_occupied") {
      slotConflictOwner.value = input.value.ownerId || "";
    } else {
      conflict.value = Number(failure.code || failure.status) === 409 || !!failure.uploadUncertain;
    }
  } finally {
    busy.value = false;
  }
}
async function verify() {
  checking.value = true;
  try {
    const result = await props.service.workspace();
    const rows = result.proposals.filter(
      (p) => p.id === props.proposal?.id || p.name === input.value.name,
    );
    verification.value = rows.length
      ? rows
          .map((p) => `${p.name} · ${p.status} · 资料版本 ${p.revision}`)
          .join("；")
      : "当前列表未找到同名方案。请关闭表单、核对列表后重新开始；当前输入仍保留。";
  } catch (e) {
    verification.value = (e as Error).message;
  } finally {
    checking.value = false;
  }
}
onBeforeUnmount(() => {
  controller?.abort();
  emit("dirty-change", false);
  emit("busy-change", false);
});
</script>
<template>
  <IterationModal
    :title="
      proposal && !copy ? '修改方案' : copy ? '复制修改方案' : '新建修改方案'
    "
    wide
    :dirty="dirty"
    :busy="busy"
    :suspended="suspended"
    @close="emit('close')"
    ><form id="iteration-proposal-form" class="iw-form" @submit.prevent="save">
      <fieldset :disabled="busy || conflict">
        <label
          >方案名称
          <input
            v-model="input.name"
            required
            maxlength="200"
            autocomplete="off"
        /></label>
        <fieldset>
          <legend>方案类型</legend>
          <div class="iw-kind-options">
            <label
              v-for="(label, key) in kinds"
              :key="key"
              :class="{ chosen: input.kind === key }"
              ><input type="radio" v-model="input.kind" :value="key" />{{
                label
              }}</label
            >
          </div>
        </fieldset>
        <div class="iw-form-grid">
          <label
            >基准版本<select aria-label="基准版本"
              v-model="input.baseVersionId"
              required
              :disabled="repositoryEnabled || (!!proposal && !copy)"
            >
              <option value="" disabled>请选择正式版本</option>
              <option v-if="proposal && !copy && !proposal.baseVersionId" :value="null">空白原型</option>
              <option v-for="v in versions" :key="v.id" :value="v.id">
                {{ v.label }}
              </option>
            </select></label
          ><label
            >负责人<select v-model="input.ownerId">
              <option :value="undefined">当前用户</option>
              <option
                v-if="
                  proposal && !people.some((p) => p.id === proposal?.ownerId)
                "
                :value="proposal.ownerId"
              >
                {{ proposal.ownerName }}
              </option>
              <option v-for="p in people" :key="p.id" :value="p.id">
                {{ p.name }}
              </option>
            </select></label
          >
        </div>
        <label
          >修改目标<textarea
            v-model="input.target"
            rows="3"
            maxlength="20000"
          /></label
        ><label
          >修改范围<textarea
            v-model="input.scope"
            rows="2"
            maxlength="20000"
          /></label
        ><label
          >备注<textarea v-model="input.notes" rows="2" maxlength="20000" />
        </label>
        <p v-if="repositoryEnabled" role="note">保存后从当前正式版本创建独立 Gitea 分支。请在本地修改、构建并推送，再同步静态产物生成预览。</p>
        <div v-else class="iw-folder">
          <div class="iw-row">
            <strong>静态原型</strong>
            <div class="iw-source-actions">
              <button type="button" class="iw-button" @click="fileChooser?.click()">
                <FileUp :size="15" />上传文件
              </button>
              <button type="button" class="iw-button" @click="chooser?.click()">
                <FolderOpen :size="15" />上传文件夹
              </button>
            </div>
            <input
              ref="fileChooser"
              type="file"
              accept=".html,.htm"
              aria-label="上传 HTML 或 HTM 原型文件"
              hidden
              @change="choose($event, 'file')"
            />
            <input
              ref="chooser"
              type="file"
              webkitdirectory
              multiple
              hidden
              aria-label="上传静态原型文件夹"
              @change="choose($event, 'folder')"
            />
          </div>
          <template v-if="folder"
            ><p>
              {{ folder.name }} · {{ folder.files.length }} 个文件 ·
              {{ (folder.size / 1048576).toFixed(1) }} MB
            </p>
            <p v-if="singleFile">入口文件：{{ folder.entryPath }}</p>
            <template v-else>
            <label
              >搜索 HTML 入口<input
                v-model="entrySearch"
                type="search"
                placeholder="输入路径筛选" /></label
            ><label
              >入口文件<select
                v-model="folder.entryPath"
                @change="folder.confirmed = false"
              >
                <option v-for="path in candidates" :key="path" :value="path">
                  {{ path }}
                </option>
              </select></label
            ><label class="iw-check"
              ><input
                v-model="folder.confirmed"
                type="checkbox"
              />确认使用此入口</label>
            </template>
            <button class="iw-link" type="button" @click="folder = null">
              {{ singleFile ? "移除文件" : "移除文件夹" }}
            </button></template
          >
          <p v-else>
            {{
              proposal && !copy
                ? "保留当前静态快照；上传新文件或文件夹可整体替换。"
                : "支持单个 HTML／HTM 文件或静态原型文件夹，最多 5,000 个文件、500 MB。"
            }}
          </p>
          <p>原型含本地图片、脚本等配套资源时，请上传完整文件夹。</p>
        </div>
      </fieldset>
      <p v-if="slotNotice" role="status">
        {{ slotNotice }}
        <button type="button" class="iw-link" :disabled="busy || checking" @click="refreshSlot">重新读取方案状态</button>
      </p>
      <p v-if="error" role="alert" class="iw-error">{{ error }}</p>
      <div v-if="conflict">
        <button
          type="button"
          class="iw-button"
          :disabled="checking"
          @click="verify"
        >
          重新读取并核对保存结果
        </button>
        <p role="status">{{ verification }}</p>
        <p>为避免覆盖或重复保存，本次表单停止发送；内容与附件已保留。</p>
      </div>
      <p v-if="busy" role="status">{{ repositoryEnabled ? '正在保存方案并登记分支任务…' : '正在上传并保存方案快照，请勿离开…' }}</p>
    </form>
    <template #footer
      ><button
        type="submit"
        form="iteration-proposal-form"
        class="iw-button primary"
        :disabled="busy || conflict || !!slotNotice || checking"
      >
        <Save :size="15" />{{ busy ? "保存中…" : "保存方案" }}
      </button></template
    ></IterationModal
  >
</template>
<style scoped>
.iw-form > fieldset {
  display: grid;
  gap: 16px;
}
.iw-form-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 14px;
}
.iw-kind-options {
  display: flex;
  gap: 8px;
  margin-top: 6px;
}
.iw-kind-options label {
  display: flex;
  align-items: center;
  gap: 6px;
  border: 1px solid var(--mj-border, #e2e8f0);
  border-radius: 6px;
  padding: 9px 12px;
}
.iw-kind-options .chosen {
  border-color: #2563eb;
  background: #eff6ff;
  color: #2563eb;
}
.iw-folder {
  border: 1px dashed var(--mj-border, #cbd5e1);
  border-radius: 8px;
  padding: 14px;
  display: grid;
  gap: 10px;
}
.iw-folder p {
  margin: 0;
  color: var(--mj-muted, #64748b);
}
.iw-check {
  display: flex !important;
  align-items: center;
  gap: 8px;
}
.iw-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
}
.iw-source-actions {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}
</style>
