from __future__ import annotations

from ..templates.models import (
    ProjectTemplate,
    ProjectTemplateOutput,
    ProjectTemplateStage,
    ProjectTemplateTask,
    lifecycle_period_for_sequence,
)


BASE_SEED_ACTOR_ID = "system:seed-dev-base-data"
BASE_STAGE_NAMES = (
    "开发立项",
    "方案确认",
    "详细设计",
    "样机验证",
    "小批中试",
    "正式上市",
)


def _template(key, project_type, description, days, tasks, outputs):
    return {
        "templateKey": key,
        "projectType": project_type,
        "description": description,
        "revision": 1,
        "stages": tuple(
            {
                "stageKey": f"stage-{index + 1}",
                "name": stage_name,
                "estimatedDays": days[index],
                "tasks": tasks[index],
                "outputs": outputs[index],
            }
            for index, stage_name in enumerate(BASE_STAGE_NAMES)
        ),
    }


BASE_TEMPLATE_DEFINITIONS = (
    _template(
        "base-software-new-v1",
        "软件新开发",
        "适用于从零建设的软件产品或主要功能模块。",
        (5, 7, 20, 10, 7, 3),
        (
            ("确认产品范围与目标", "完成架构可行性预研", "落实研发资源与里程碑"),
            ("评审需求与交互方案", "评审系统架构与接口", "确认测试及发布策略"),
            ("完成模块详细设计", "完成数据与接口设计", "评审开发及测试用例"),
            ("构建软件集成版本", "执行功能与回归测试", "完成性能及安全验证"),
            ("执行灰度发布", "验证监控告警与容量", "完成正式发布演练"),
            ("完成生产发布验收", "完成文档培训与交接", "组织项目复盘"),
        ),
        (
            ("软件项目立项书", "需求范围基线", "资源与排期计划"),
            ("产品方案评审记录", "软件技术方案", "风险与依赖清单"),
            ("软件详细设计说明", "接口与数据模型文档", "测试用例基线"),
            ("软件集成版本", "系统测试报告", "缺陷闭环清单"),
            ("灰度验证报告", "运行监控检查表", "发布与回滚方案"),
            ("发布验收报告", "运维与用户文档", "项目复盘报告"),
        ),
    ),
    _template(
        "base-software-improvement-v1",
        "软件优化修复",
        "适用于现有软件的缺陷修复、性能优化和小范围能力改进。",
        (3, 3, 7, 5, 3, 2),
        (
            ("复现问题并确认影响范围", "分析根因与变更风险", "确定修复版本及负责人"),
            ("评审修复方案", "确认兼容性影响", "制定回归测试范围"),
            ("完成代码修复与评审", "补充自动化测试", "更新配置及数据脚本"),
            ("构建候选修复版本", "执行定向与全量回归", "验证性能及安全影响"),
            ("执行小流量验证", "监控核心指标与日志", "确认回滚预案可用"),
            ("发布正式修复版本", "确认线上问题关闭", "归档修复经验"),
        ),
        (
            ("问题复现记录", "根因分析报告", "修复排期计划"),
            ("修复方案评审记录", "兼容性评估清单", "回归测试计划"),
            ("代码变更说明", "自动化测试记录", "配置与脚本清单"),
            ("候选修复版本", "回归测试报告", "质量风险清单"),
            ("灰度观察报告", "核心指标对比", "回滚验证记录"),
            ("正式修复版本", "线上验证记录", "问题复盘报告"),
        ),
    ),
    _template(
        "base-hardware-new-v1",
        "硬件新开发",
        "适用于新硬件产品的结构、电路、嵌入式和量产导入。",
        (7, 10, 20, 21, 30, 10),
        (
            ("确认硬件需求与成本目标", "完成关键器件预研", "落实研发及供应链资源"),
            ("评审整机技术方案", "确认结构与电路架构", "完成器件及供应风险评估"),
            ("完成结构与热设计", "完成原理图及 PCB 设计", "完成嵌入式详细设计"),
            ("完成首轮样机装配", "执行功能与可靠性验证", "关闭样机问题清单"),
            ("执行小批试产", "验证工装与生产流程", "完成质量及认证复核"),
            ("完成量产上市验收", "完成生产售后交接", "组织项目复盘"),
        ),
        (
            ("硬件项目立项书", "产品规格与成本目标", "资源与采购计划"),
            ("整机方案评审记录", "结构电路架构方案", "器件风险清单"),
            ("结构设计图纸", "原理图与 PCB 资料", "嵌入式设计说明"),
            ("样机与装配记录", "样机验证报告", "样机问题闭环清单"),
            ("小批试产报告", "生产工艺与工装资料", "质量认证复核记录"),
            ("量产上市验收报告", "生产与售后资料", "项目复盘报告"),
        ),
    ),
    _template(
        "base-hardware-improvement-v1",
        "硬件优化修复",
        "适用于现有硬件的故障修复、降本替代和局部设计优化。",
        (5, 7, 14, 14, 21, 7),
        (
            ("确认故障或优化目标", "分析失效根因与批次影响", "确定变更范围及资源"),
            ("评审硬件变更方案", "确认器件替代与兼容性", "评估库存及供应链影响"),
            ("完成结构电路变更设计", "更新固件适配设计", "完成工程变更评审"),
            ("制作工程验证样机", "执行对比与可靠性测试", "关闭验证问题清单"),
            ("执行变更小批试产", "验证生产与检验标准", "确认库存切换方案"),
            ("完成量产变更切换", "同步售后及生产资料", "归档变更复盘"),
        ),
        (
            ("硬件问题分析报告", "影响批次清单", "变更立项与排期"),
            ("硬件变更方案", "兼容性评估报告", "供应链影响清单"),
            ("结构电路变更资料", "固件适配说明", "工程变更评审记录"),
            ("工程验证样机", "可靠性对比报告", "验证问题闭环清单"),
            ("变更试产报告", "生产检验标准", "库存切换计划"),
            ("量产切换确认单", "售后与生产通知", "工程变更复盘报告"),
        ),
    ),
)


def seed_missing_base_templates(*, actor_user_id=BASE_SEED_ACTOR_ID, dry_run=False):
    result = {"created": 0, "skipped": 0, "stages": 0, "tasks": 0, "outputs": 0}
    templates = {}
    for definition in BASE_TEMPLATE_DEFINITIONS:
        existing = ProjectTemplate.objects.filter(template_key=definition["templateKey"]).first()
        if existing is None:
            existing = ProjectTemplate.objects.filter(
                project_type=definition["projectType"],
                revision=definition["revision"],
            ).first()
        if existing is not None:
            result["skipped"] += 1
            templates[definition["projectType"]] = existing
            continue
        if dry_run:
            result["created"] += 1
            result["stages"] += len(definition["stages"])
            result["tasks"] += sum(len(stage["tasks"]) for stage in definition["stages"])
            result["outputs"] += sum(len(stage["outputs"]) for stage in definition["stages"])
            continue

        template = ProjectTemplate.objects.create(
            template_key=definition["templateKey"],
            project_type=definition["projectType"],
            revision=definition["revision"],
            description=definition["description"],
            is_active=True,
            created_by_user_id=actor_user_id,
            updated_by_user_id=actor_user_id,
        )
        for stage_index, stage_definition in enumerate(definition["stages"]):
            stage = ProjectTemplateStage.objects.create(
                template=template,
                stage_key=stage_definition["stageKey"],
                name=stage_definition["name"],
                sequence_no=stage_index + 1,
                lifecycle_period=lifecycle_period_for_sequence(stage_index + 1),
                estimated_days=stage_definition["estimatedDays"],
                is_active=True,
            )
            ProjectTemplateTask.objects.bulk_create([
                ProjectTemplateTask(
                    template_stage=stage,
                    task_key=f"{stage.stage_key}-task-{task_index + 1}",
                    name=name,
                    description="",
                    is_fixed=True,
                    sort_order=task_index,
                )
                for task_index, name in enumerate(stage_definition["tasks"])
            ])
            ProjectTemplateOutput.objects.bulk_create([
                ProjectTemplateOutput(
                    template_stage=stage,
                    output_key=f"{stage.stage_key}-output-{output_index + 1}",
                    name=name,
                    is_required=True,
                    sort_order=output_index,
                )
                for output_index, name in enumerate(stage_definition["outputs"])
            ])
            result["stages"] += 1
            result["tasks"] += len(stage_definition["tasks"])
            result["outputs"] += len(stage_definition["outputs"])
        result["created"] += 1
        templates[definition["projectType"]] = template
    return templates, result
