# 物料档案文件离线导入

本次维护只新增物料主档，不开放页面或 API 导入能力，不修改结构、产品或 BOM。维护脚本位于 `backend/scripts/import_material_archive.py`，使用当前正式后端镜像中的模型及字段校验；无需重新发布服务。保留工作树中其他未发布修改。

## 固定输入与规则

- 输入：`program_resource/产品档案物料转换完成-20261117-140302/物料档案_字段转换完成.xls`。
- SHA-256：`482b8ca71d25c3ccf89bedce9ef3af34251b60eda9d07073265e9d61904a397c`。
- 只读取新增候选作为创建来源，从质量核查工作表选择控制字符、疑似字符丢失、规格零值、疑似错填及参数矛盾，共64条固定暂缓；暂缓编码摘要为 `533527151f3b83cf10e93aac2d18fafb522ac2f51fa1ef6399e56af277ea8d22`。
- 创建28,594条；原表3,105条同码只保留，不覆盖或恢复。152条分类仅映射三级科目，不创建独立物料。
- 按文本保留代码、名称、规格、全称及科目；来源为外购／自制／委外；单位和物料分类留空。新增状态启用，其他字段沿用模型默认。创建和修改身份为 `system-material-file-import`／“物料档案文件导入”，使用当前平台时间。

## 执行方式

在当前后端Python 3.11环境的临时工作目录放入脚本和输入文件，指定 `PYTHONPATH=/app`，运行：

```bash
python import_material_archive.py materials.xls --report-dir preflight
python import_material_archive.py materials.xls --report-dir applied --apply --expected-digest <preflight.json中的digest>
python import_material_archive.py materials.xls --report-dir replay
```

报告目录必须为空。预检事务强制只读；摘要绑定源文件、规则、暂缓清单、脚本和运行时模型／校验代码、物料全部字段快照。写入时在最外层事务取得物料表 `SHARE ROW EXCLUSIVE` 锁，允许查询，阻止并发 DML；15秒锁等待上限、120秒单语句上限。持锁后摘要不符、候选同码冲突、原有物料变化、数量／字段不符或其他业务表变化均整批回滚。重复预检只跳过字段一致且仍启用的已导入候选，同码差异必须处理后重新预检。

提交时同事务保存一条 `materialImport` 批次审计；新增ID／代码／原行号清单、保留和暂缓清单、完整摘要另行归档。提交后报告写入失败会明确输出“事务已提交”，必须按批次审计及实际物料只读核查，不能直接重试或回灌。

## 验证与恢复

测试脚本 `backend/scripts/test_import_material_archive.py` 仅允许 `MATERIAL_IMPORT_ISOLATED_TEST=1` 且数据库名以 `material_import_test` 开头的独立 PostgreSQL。使用正式镜像、只连隔离 PostgreSQL 的网络命名空间，不加载生产 Secret。覆盖全文件规则、固定64条、字段校验、前导零、默认只读、同码保护、废弃保护、摘要失效、并发锁、审计失败回滚和幂等。

备份写入前核对 `backups/` 底层为 `/dev/sda` XFS、UUID `b6a8a116-d267-4755-b300-758729d7750b`。直接 `pg_dump --format=custom --no-owner --no-acl` 导出正式库，检查归档并恢复到隔离库完成全量试导入，不调用会重新生成平台配置的备份包装脚本。

当前基线3,122条，成功后总数31,716、启用31,712、废弃且软删除4条。逐条比对全部新增字段和原有物料全字段，并确认产品、BOM、价格和权限数据不变。64条不新增；其他现有17条不在输入内的物料也保留。除本次批次审计外，不修改原有审计。

单位留空会被采购现有自动同步校验阻断，本次不推测单位、不修改采购同步规则。下游同步观测通过现有正式 API 或服务日志，不直连其他应用数据库。

失败不自动恢复数据库。提交后撤销必须先检查新增记录的后续引用、修改及下游同步，再单独制定恢复方案；不得用全库备份覆盖后续业务写入。
