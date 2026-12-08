<script setup>
import { computed } from "vue";
import { expenseCategoryNeedsSelection } from "@/utils/expenseCategories";
import { Blocks, BriefcaseBusiness, BusFront, CarFront, Fuel, HandPlatter, Hotel, NotebookPen, Phone, Plane, TrainFront, TramFront, Utensils, ParkingCircle, Users, TicketsPlane, LayoutGrid } from "@lucide/vue";

const props = defineProps({
  category: { type: String, default: "" },
  compact: Boolean,
  wrapLabel: Boolean,
});

// One visual mapping for saved rows, detail headings and category choices.
// Aliases only affect presentation; they never create or rename business types.
const appearances = [
  { names: ["住宿费", "住宿"], icon: Hotel, tone: "bg-amber-50 text-amber-600" },
  { names: ["飞机", "机票", "飞机票"], icon: Plane, tone: "bg-blue-50 text-blue-600" },
  { names: ["打车", "打车费", "出租车", "网约车"], icon: CarFront, tone: "bg-amber-50 text-amber-600" },
  { names: ["交通费", "市内交通", "地铁/公交", "地铁／公交", "地铁", "公交", "长途汽车"], icon: BusFront, tone: "bg-cyan-50 text-cyan-600" },
  { names: ["产品安装", "安装费"], icon: Blocks, tone: "bg-indigo-50 text-indigo-500" },
  { names: ["差旅费"], icon: BriefcaseBusiness, tone: "bg-violet-50 text-violet-600" },
  { names: ["自驾油费补贴", "里程补贴"], icon: Fuel, tone: "bg-orange-50 text-orange-600" },
  { names: ["办公费", "办公用品"], icon: NotebookPen, tone: "bg-indigo-50 text-indigo-600" },
  { names: ["餐费", "餐饮费"], icon: Utensils, tone: "bg-orange-50 text-orange-600" },
  { names: ["业务招待费"], icon: HandPlatter, tone: "bg-rose-50 text-rose-600" },
  { names: ["通讯费", "网络费+通讯费用"], icon: Phone, tone: "bg-sky-50 text-sky-600" },
  { names: ["火车", "火车票"], icon: TrainFront, tone: "bg-teal-50 text-teal-600" },
  { names: ["高铁票", "高铁", "动车"], icon: TramFront, tone: "bg-blue-50 text-blue-600" },
  { names: ["退票/改签"], icon: TicketsPlane, tone: "bg-teal-50 text-teal-600" },
  { names: ["过路费", "租车费"], icon: CarFront, tone: "bg-amber-50 text-amber-600" },
  { names: ["停车费"], icon: ParkingCircle, tone: "bg-amber-50 text-amber-600" },
  { names: ["招聘费"], icon: Users, tone: "bg-orange-50 text-orange-600" },
];
const fallback = { icon: LayoutGrid, tone: "bg-blue-50 text-blue-400" };
const appearance = computed(() => appearances.find(entry => entry.names.includes(props.category.trim())) || fallback);
</script>

<template>
  <span class="expense-category-label contents md:inline-flex md:max-w-full md:min-w-0 md:items-center md:gap-2 md:align-middle">
    <span class="expense-category-symbol hidden shrink-0 items-center justify-center rounded-full md:inline-flex" :class="[appearance.tone, compact ? 'h-6 w-6' : 'h-8 w-8']" aria-hidden="true">
      <component :is="appearance.icon" :class="compact ? 'h-3.5 w-3.5' : 'h-4 w-4'" :stroke-width="2" />
    </span>
    <span class="min-w-0" :class="wrapLabel ? 'whitespace-normal wrap-anywhere' : compact ? 'md:truncate' : 'md:whitespace-normal md:break-words'"><template v-if="expenseCategoryNeedsSelection(category)"><span class="hidden md:inline">请选择费用类型</span><span class="md:hidden">{{ category }}</span></template><template v-else>{{ category }}</template></span>
  </span>
</template>
