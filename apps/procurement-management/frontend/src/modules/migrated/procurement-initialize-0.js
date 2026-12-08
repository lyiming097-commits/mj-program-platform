// Generated initialization; source declaration order is significant.
export function initialize(ctx) {
ctx.roles = {
      buyer: {
        label: "采购员：张敏",
        hint: "只能查看本人负责的采购单、供应商与到货节点。",
      },
      leader: {
        label: "采购主管：李强",
        hint: "可查看采购团队订单、询价记录、交期风险与负责人。",
      },
      warehouse: {
        label: "仓库：周工",
        hint: "可查看到货、验收、入库和库存关联信息。",
      },
      finance: {
        label: "财务：王会计",
        hint: "可查看对账、付款申请、发票与采购辅助费用。",
      },
      manager: {
        label: "管理人员：陈总",
        hint: "管理人员可跨部门查看全部采购单、风险、节点记录和负责人。",
      },
    };
ctx.accountSets = [
      {
        id: "mj",
        code: "MJ-001",
        name: "杭州迈杰教育科技有限公司",
        shortName: "迈杰教育",
        entityType: "教育科技帐套",
        period: "2026 年 09 月",
        owner: "迈杰采购中心",
        status: "启用",
        includeInConsolidation: true,
      },
      {
        id: "baonuo",
        code: "BN-001",
        name: "杭州宝诺智能科技有限公司",
        shortName: "宝诺智能",
        entityType: "智能科技帐套",
        period: "2026 年 09 月",
        owner: "宝诺采购中心",
        status: "启用",
        includeInConsolidation: true,
      },
      {
        id: "zhixue",
        code: "ZX-001",
        name: "杭州智学未来科技有限公司",
        shortName: "智学未来",
        entityType: "未来科技帐套",
        period: "2026 年 09 月",
        owner: "智学采购中心",
        status: "启用",
        includeInConsolidation: true,
      },
      {
        id: "youxue",
        code: "YX-001",
        name: "浙江优学时代教育装备有限公司",
        shortName: "优学时代",
        entityType: "教育装备帐套",
        period: "2026 年 09 月",
        owner: "优学采购中心",
        status: "启用",
        includeInConsolidation: true,
      },
      {
        id: "dechang",
        code: "DC-001",
        name: "杭州德昌视讯科技有限公司",
        shortName: "德昌视讯",
        entityType: "视讯科技帐套",
        period: "2026 年 09 月",
        owner: "德昌采购中心",
        status: "启用",
        includeInConsolidation: true,
      },
      {
        id: "defeng",
        code: "DF-001",
        name: "杭州德峰智能科技有限公司",
        shortName: "德峰智能",
        entityType: "智能科技帐套",
        period: "2026 年 09 月",
        owner: "德峰采购中心",
        status: "启用",
        includeInConsolidation: true,
      },
    ];
ctx.requestDepartmentOptions = [
      { value: "销售部", label: "销售部" },
      { value: "研发部", label: "研发部" },
      { value: "生产部", label: "生产部" },
      { value: "行政部", label: "行政部" },
      { value: "项目管理部", label: "项目管理部" },
    ];
ctx.requesterOptions = [
      { value: "周扬", label: "周扬 · 销售部", department: "销售部" },
      { value: "王芳", label: "王芳 · 研发部", department: "研发部" },
      { value: "陈楠", label: "陈楠 · 生产部", department: "生产部" },
      { value: "刘雯", label: "刘雯 · 行政部", department: "行政部" },
      { value: "赵倩", label: "赵倩 · 项目管理部", department: "项目管理部" },
    ];
ctx.lineColumnCatalog = [
      { key: "productCode", label: "产品代码" },
      { key: "brand", label: "品牌" },
      { key: "productName", label: "产品名称" },
      { key: "model", label: "型号" },
      { key: "unitPrice", label: "单价" },
      { key: "unit", label: "单位" },
      { key: "quantity", label: "数量" },
      { key: "arrivalDate", label: "到货时间" },
      { key: "amount", label: "金额" },
      { key: "supplierContact", label: "供应商联系方式" },
      { key: "note", label: "备注" },
    ];
ctx.lineColumnByLabel = Object.fromEntries(ctx.lineColumnCatalog.map(column => [column.label, column.key]));
ctx.appSettingsStorageKey = "mj-purchase-settings-v1";
ctx.defaultAppSettings = {
      productLibrary: ctx.window.mjProductLibrary.normalize(),
      demandTypes: ["销售任务单采购", "研发采购", "车间辅材采购", "临时采购"],
      departments: ctx.requestDepartmentOptions.map(item => item.value),
      orderTypes: ["原材料", "零部件", "外协加工", "办公及耗材"],
      purchaseExpenseCategories: ["运输费用", "搬运费用", "卸货费用", "检测费用", "包装费用", "仓储费用", "安装调试费用", "其他采购辅助费用"],
      paymentMethods: ["银行转账", "网银支付", "承兑汇票", "现金", "其他"],
      paymentTerms: ["款到发货", "货到验收后付款", "月结30天", "按采购节点付款", "按合同约定"],
      invoiceTypes: ["增值税专用发票", "增值税普通发票", "电子发票", "其他"],
      arrivalStatuses: ["待到货", "部分到货", "已到货", "到货异常", "已取消"],
      inspectionResults: ["待验收", "验收合格", "部分合格", "验收异常", "待复验"],
      warehouseLocations: ["余杭仓", "临平仓", "行政仓", "待指定"],
      supplierStatuses: ["合作中", "待开发", "暂停合作", "已停用"],
      workflowDays: {
        request: 1,
        approval: 1,
        quote: 3,
        order: 2,
        placed: 5,
        arrival: 2,
        inspect: 1,
        warehouse: 1,
        invoice: 2,
        payment: 2,
        expense: 1,
        archive: 1,
      },
      reminderRules: {
        dueSoonDays: 2,
        overdueGraceDays: 1,
      },
      targetDateRules: {
        salesProductionDays: 7,
        salesReserveDays: 3,
        stockReserveDays: 5,
        departmentReserveDays: 2,
        rdReserveDays: 5,
      },
      businessRules: {
        allowInvoicePartialMatch: true,
        allowExpenseMultipleAllocation: true,
        requireSupplierForInvoice: true,
        requirePurchaseOrderForInvoice: true,
      },
      defaultDetailMode: "remark",
      templates: [
        {
          id: "standard",
          name: "标准采购明细",
          columns: ctx.lineColumnCatalog.map(column => column.key),
        },
        {
          id: "simple",
          name: "简版物料明细",
          columns: ["productName", "model", "unit", "quantity", "note"],
        },
      ],
    };
ctx.appSettings = ctx.loadAppSettings();
ctx.requestDetailMode = ctx.appSettings.defaultDetailMode || "remark";
ctx.requestLineRows = [{}];
ctx.requestTemplateId = ctx.appSettings.templates[0]?.id || "standard";
ctx.taskPoolOnly = false;
ctx.linkedSalesOrders = [
      {
        orderNo: "MJ-2026-09-017",
        displayNo: "MJ-2026-09-017 辽宁理工",
        customerName: "辽宁辽河数字科技有限公司",
        orderDate: "2026-09-23",
        projectName: "无",
        packageMethod: "围板箱包装",
        salesperson: "李玉堂",
        creator: "沈建芬",
        orderType: "销售-产品订单",
        warranty: "三年",
        deliveryDate: "2026-10-10",
        lines: [
          {
            productCode: "9.1.12.0202",
            materialAttribute: "自制",
            productName: "多功能电子讲台",
            model: "ELCP-LC（立式机柜）",
            unit: "套",
            quantity: 1,
            deliveryDate: "2026-10-10",
            category: "定制",
            assemblyType: "整装",
            labelContent: "标准",
            brandModel: "迈杰",
            customContent: "1200×620×900（桌面高度）；含单屏显示器支架",
          },
          {
            productCode: "9.1.12.0267",
            materialAttribute: "自制",
            productName: "讲桌屏幕支架",
            model: "MSCP-11（手动单屏）",
            unit: "套",
            quantity: 1,
            deliveryDate: "2026-10-10",
            category: "定制",
            assemblyType: "整装",
            labelContent: "标准",
            brandModel: "迈杰",
            customContent: "",
          },
          {
            productCode: "9.1.10.0081",
            materialAttribute: "自制",
            productName: "智慧财税无尘白板（含多媒体系统管理软件V1.0）",
            model: "TIWB1610L-THP86/T2（备注电视型号）",
            unit: "套",
            quantity: 1,
            deliveryDate: "2026-10-10",
            category: "定制",
            assemblyType: "整装",
            labelContent: "标准",
            brandModel: "迈杰",
            customContent: "配置：客供一体机 + 92寸书写铝蜂窝绿板 + 客供一体机，柜一起；整机尺寸 2053×1222×120mm",
          },
        ],
      },
    ];
ctx.productBomCatalog = {
      "9.1.12.0202": {
        productCode: "9.1.12.0202",
        productName: "多功能电子讲台",
        model: "ELCP-LC（立式机柜）",
        version: "BOM多级展开 · 已审核",
        unit: "套",
        materials: [
          [".1", "1.1.01.0027", "机攻螺丝M4×12十字沉头", "镀白锌4.8级", "外购", "个", 6],
          [".1", "1.1.01.0071", "机攻螺丝M3×16十字盘头", "镀镍5.8级", "外购", "个", 2],
          [".1", "1.1.01.0103", "机攻螺丝M4×8十字盘头", "镀蓝白锌4.8级", "外购", "颗", 18],
          [".1", "1.1.01.1109", "机攻螺丝M4×6十字沉头", "镀白锌5.8级", "外购", "个", 2],
          [".1", "1.1.01.1639", "机攻螺丝M4×4 十字盘头带垫", "镀镍6.8级", "外购", "颗", 8],
          [".1", "1.1.02.1634", "自攻螺丝ST4×12十字沉头", "304不锈钢", "外购", "个", 15],
          [".1", "1.1.02.1635", "自攻螺丝ST4×20十字沉头", "304不锈钢", "外购", "个", 72],
          [".1", "1.1.11.0025", "盖形螺母M4", "镀镍", "外购", "颗", 4],
          [".1", "1.1.11.5014", "内嵌螺母", "M4*18", "外购", "个", 4],
          [".1", "1.1.12.0005", "平垫圈M6", "厚度1.5mm，镀蓝白锌", "外购", "个", 4],
          [".1", "1.2.04.0060", "不锈钢抽芯铆钉M3.2×6", "", "外购", "个", 8],
          [".1", "1.3.99.0055", "10A五孔电源插座", "FT-101", "外购", "个", 2],
          [".1", "1.7.01.0358", "定位木榫", "φ8", "外购", "个", 2],
          [".1", "1.8.02.0350", "19MM转舌锁(通用)", "M109-10(颜色镀镍)", "外购", "个", 3],
          [".1", "1.8.02.0383", "仿合金正长方形办公家具塑料线盒", "", "外购", "个", 1],
          [".1", "1.8.02.0639", "40*M8调节脚垫", "40*M8*18mm", "外购", "个", 4],
          [".1", "1.8.02.1072", "8寸20厘米黑色滑轨（实际单位为：对）", "", "外购", "个", 1],
          [".1", "1.8.02.1493", "7字套筒扳手13MM", "", "外购", "个", 1],
          [".1", "4.2.05.3399", "迈杰单屏折叠支架组件", "", "自制", "套", 1],
          ["..2", "1.1.01.0072", "机攻螺丝M8×30内六角圆柱头", "镀蓝白锌8.8级", "外购", "颗", 1],
          ["..2", "1.1.01.0102", "机攻螺丝M3×6十字盘头", "镀白锌4.8级", "外购", "颗", 8],
          ["..2", "1.1.01.0105", "机攻螺丝M4×6十字盘头", "镀白锌5.8级", "外购", "颗", 22],
          ["..2", "1.1.01.1688", "304塞打螺丝5XM4X8", "8.8级 黑色", "外购", "颗", 2],
          ["..2", "1.1.11.0028", "尼龙防松螺母M4", "镀蓝白锌", "外购", "个", 2],
          ["..2", "1.8.02.1369", "304不锈钢合页", "37*35*2mm", "外购", "个", 2],
          ["..2", "1.8.02.1417", "压缩弹簧线径1.5mm外径15mm长度100mm", "", "外购", "颗", 1],
          ["..2", "1.8.02.1418", "T型塑料垫M5-1.7白色", "", "外购", "颗", 2],
          ["..2", "3.1.01.0561", "铰链轴左内盖", "黑色ABS", "外购", "个", 1],
          ["..2", "3.1.01.0562", "铰链轴右内盖", "黑色ABS", "外购", "个", 1],
          ["..2", "3.1.01.0563", "铰链轴左外盖", "黑色ABS", "外购", "个", 1],
          ["..2", "3.1.01.0564", "铰链轴右外盖", "黑色ABS", "外购", "个", 1],
          ["..2", "4.1.01.0705", "阻尼转轴", "543-M6-8.5-2NM(20Kgf.cm)", "外购", "个", 2],
          ["..2", "4.2.10.2584", "讲台单屏支架安装板喷塑", "黑沙（金秋HA3131）", "自制", "套", 1],
          ["...3", "4.2.08.4375", "讲台单屏支架安装板", "", "自制", "套", 1],
          ["....4", "2.1.01.0005", "冷板2.0mm", "2.0*1250*2500mm", "外购", "张", 0.002],
          ["..2", "4.2.10.2585", "讲台单屏支架导向杆喷塑", "黑沙（金秋HA3131）", "自制", "套", 1],
          ["...3", "4.2.08.4376", "讲台单屏支架导向杆", "", "自制", "套", 1],
          ["....4", "2.1.01.0005", "冷板2.0mm", "2.0*1250*2500mm", "外购", "张", 0.00025],
          ["..2", "4.2.10.2586", "讲台单屏支架盖板喷塑", "黑沙（金秋HA3131）", "自制", "套", 1],
          ["...3", "4.2.08.4377", "讲台单屏支架盖板", "", "自制", "套", 1],
          ["....4", "2.1.01.0005", "冷板2.0mm", "2.0*1250*2500mm", "外购", "张", 0.0012],
          ["..2", "4.2.10.2587", "讲台单屏支架撑杆喷塑", "黑沙（金秋HA3131）", "自制", "套", 1],
          ["...3", "4.2.08.4378", "讲台单屏支架撑杆", "", "自制", "套", 1],
          ["....4", "2.1.01.0005", "冷板2.0mm", "2.0*1250*2500mm", "外购", "张", 0.0014],
          ["..2", "4.2.10.2588", "讲台单屏支架弹簧顶片喷塑", "黑沙（金秋HA3131）", "自制", "套", 1],
          ["...3", "4.2.08.4379", "讲台单屏支架弹簧顶片", "", "自制", "套", 1],
          ["....4", "2.1.01.0003", "冷板1.5mm", "1.5*1250*2500mm", "外购", "张", 0.0012],
          ["..2", "4.2.10.2589", "讲台单屏支架弹簧调节盒喷塑", "黑沙（金秋HA3131）", "自制", "套", 1],
          ["...3", "4.2.08.4380", "讲台单屏支架弹簧调节盒", "", "自制", "套", 1],
          ["....4", "2.1.01.0005", "冷板2.0mm", "2.0*1250*2500mm", "外购", "张", 0.0011],
          ["....4", "2.1.01.0013", "冷板0.6mm", "0.6*1250*2500mm", "外购", "块", 0.00021],
          [".1", "4.2.05.3407", "讲桌木板一套-组件", "详见图纸", "自制", "套", 1],
          ["..2", "1.7.01.0162", "刨花板双订制阳光白-H008", "1220*2440*25MM E0", "外购", "张", 0.334],
          ["..2", "1.7.01.0181", "刨花板双订制阳光白-H008", "1220*2440*18MM E0", "外购", "张", 0.1667],
          ["..2", "1.7.01.0226", "暖白色封边条", "1.0*22MM，200米/卷", "外购", "米", 3.2],
          ["..2", "1.7.01.0236", "暖白色封边条", "1.5*30MM,100米/卷", "外购", "米", 3.7],
          ["..2", "1.7.01.0261", "鸿森粉橡色双面免漆刨花板", "1220*2440*25mm", "外购", "张", 1],
          ["..2", "1.7.01.0451", "YZ2322 粉橡封边条", "1.5*30mm", "外购", "米", 10.2],
          [".1", "4.2.10.2644", "讲桌钣金组件喷塑一套-喷塑", "白沙，金秋EMA25517", "自制", "套", 1],
          ["..2", "4.2.08.4436", "讲桌钣金一套-组件", "详见图纸", "自制", "套", 1],
          ["...3", "1.1.11.0022", "焊接螺母M8", "本色8.8级,带焊点", "外购", "颗", 4],
          ["...3", "1.1.11.0058", "压铆螺母M4-1", "镀蓝白锌", "外购", "个", 24],
          ["...3", "1.1.11.0064", "焊接螺母M4", "本色,无焊点", "外购", "颗", 2],
          ["...3", "1.2.04.0056", "压铆螺钉M4-8", "镀蓝白锌", "外购", "颗", 2],
          ["...3", "1.2.04.1634", "压铆螺母柱4-18不通孔", "外径6.0mm", "外购", "个", 4],
          ["...3", "2.1.01.0005", "冷板2.0mm", "2.0*1250*2500mm", "外购", "张", 0.01],
          ["...3", "2.1.01.0007", "冷板3.0mm", "3.0*1250*2500mm", "外购", "块", 0.05],
          ["...3", "2.1.01.0086", "冷板0.7mm", "1250*2500*0.7MM", "外购", "张", 2],
        ],
      },
    };
ctx.materialInventoryCatalog = {
      "1.1.01.0027": { stockA: 18, stockB: 5, occupied: 6, pendingInspection: 0 },
      "1.1.01.0103": { stockA: 20, stockB: 0, occupied: 4, pendingInspection: 0 },
      "1.1.02.1634": { stockA: 12, stockB: 0, occupied: 0, pendingInspection: 0 },
      "1.1.02.1635": { stockA: 40, stockB: 15, occupied: 8, pendingInspection: 0 },
      "1.3.99.0055": { stockA: 1, stockB: 0, occupied: 0, pendingInspection: 0 },
      "1.7.01.0162": { stockA: 0.2, stockB: 0, occupied: 0, pendingInspection: 0 },
      "1.7.01.0226": { stockA: 2, stockB: 0, occupied: 0, pendingInspection: 0 },
      "1.7.01.0451": { stockA: 6, stockB: 0, occupied: 0, pendingInspection: 0 },
      "2.1.01.0005": { stockA: 0.005, stockB: 0, occupied: 0, pendingInspection: 0 },
      "2.1.01.0086": { stockA: 0, stockB: 0, occupied: 0, pendingInspection: 0 },
      "4.2.05.3399": { stockA: 0, stockB: 0, occupied: 0, pendingInspection: 0 },
      "4.2.05.3407": { stockA: 0, stockB: 0, occupied: 0, pendingInspection: 0 },
      "4.2.10.2584": { stockA: 0, stockB: 0, occupied: 0, pendingInspection: 0 },
      "4.2.10.2644": { stockA: 0, stockB: 0, occupied: 0, pendingInspection: 0 },
    };
ctx.stages = [
      { id: "all", label: "全部执行中", count: 24 },
      { id: "request", label: "采购需求", count: 4 },
      { id: "quote", label: "BOM拆料", count: 3 },
      { id: "order", label: "采购合同", count: 2 },
      { id: "placed", label: "订单审批", count: 7 },
      { id: "arrival", label: "到货检验", count: 5 },
      { id: "warehouse", label: "采购入库", count: 3 },
      { id: "payment", label: "采购付款", count: 2 },
      { id: "invoice", label: "进项发票", count: 0 },
      { id: "expense", label: "辅费登记", count: 0 },
      { id: "done", label: "归档", count: 6 },
    ];
ctx.procurementNodes = [
      { id: "request", name: "采购需求", stageIds: ["request"], role: "商务/销售", requirement: "同步销售任务单或其他采购需求，确认产品、数量、交期和定制要求。" },
      { id: "bom", name: "BOM拆料", stageIds: ["quote"], role: "计划采购/技术", requirement: "根据销售任务单查询 BOM，拆出外采、内产、委外和库存可用材料。" },
      { id: "order", name: "采购合同", stageIds: ["order"], role: "采购员", requirement: "材料不够时制作采购合同，确认供应商、价格、数量、交期和付款条款。" },
      { id: "placed", name: "订单审批", stageIds: ["placed"], role: "采购主管", requirement: "审批采购订单的供应商、价格、数量、金额、交期和付款规则。" },
      { id: "inspection", name: "到货检验", stageIds: ["arrival", "inspect"], role: "仓库/质检", requirement: "登记外采到货、委外回收、内产半成品，并完成数量和质量检验。" },
      { id: "warehouse", name: "采购入库", stageIds: ["warehouse"], role: "仓库", requirement: "检验合格后办理材料或半成品入库，形成可追溯入库记录。" },
      { id: "payment", name: "采购付款", stageIds: ["payment"], role: "财务", requirement: "核对对账单、付款申请和付款凭证。" },
      { id: "invoice", name: "进项发票", stageIds: ["invoice"], role: "财务", requirement: "登记发票类型、税率、号码和认证状态，并匹配采购订单内容。" },
      { id: "expense", name: "辅费登记", stageIds: ["expense"], role: "采购/财务", requirement: "登记运输、搬运、检测等采购辅助费用。" },
      { id: "archive", name: "归档", stageIds: ["done"], role: "采购员", requirement: "整理报价、合同、验收、入库和付款凭证。" },
    ];
ctx.processSteps = [
      { id: "request", nodeId: "request", name: "采购需求", role: "商务/销售", requirement: "确认采购需求来源、产品、数量、交期和定制要求。" },
      { id: "quote", nodeId: "bom", name: "BOM拆料", role: "计划采购/技术", requirement: "按销售任务单查询 BOM，拆分外采、内产、委外。" },
      { id: "order", nodeId: "order", name: "采购合同", role: "采购员", requirement: "外采材料不足时制作采购合同，确认供应商、价格、交期和付款条款。" },
      { id: "placed", nodeId: "placed", name: "订单审批", role: "采购主管", requirement: "审批采购订单的供应商、价格、数量、金额和付款规则。" },
      { id: "arrival", nodeId: "inspection", name: "到货检验", role: "采购/仓库/质检", requirement: "登记到货并核对数量、规格、外观和质量结果。" },
      { id: "warehouse", nodeId: "warehouse", name: "采购入库", role: "仓库", requirement: "检验合格后登记入库数量、库位和入库单号。" },
      { id: "payment", nodeId: "payment", name: "采购付款", role: "财务", requirement: "核对采购订单、入库记录、对账单和付款申请。" },
      { id: "invoice", nodeId: "invoice", name: "进项发票", role: "财务", requirement: "登记供应商进项发票，并按采购订单内容完成匹配。" },
      { id: "expense", nodeId: "expense", name: "辅费登记", role: "采购/财务", requirement: "登记运输、搬运、检测等采购辅助费用并归集到订单。" },
      { id: "archive", nodeId: "archive", name: "归档", role: "采购员", requirement: "整理报价、合同、验收、入库和付款凭证。" },
    ];
ctx.orders = [
      {
        id: "MJ-CG-2026-001",
        name: "实验室木作配件补充采购",
        supplier: "杭州森工木业",
        supplierShort: "杭州森工木业",
        items: "桦木多层板、封边条、木作连接件",
        itemCount: "3 类物料 · 210 件",
        stage: "request",
        stageLabel: "采购需求",
        progress: 12,
        due: "2026-09-18",
        dueLabel: "剩 6 天",
        buyer: "张敏",
        owner: "李强",
        action: "去询价",
        tone: "waiting",
        amount: "¥18,600",
        type: "原材料",
        warehouse: "余杭仓",
        note: "配合 10 月第一批实验室项目备料，需优先确认板材含水率与封边颜色。",
        lines: [
          ["桦木多层板 18mm", "40 张", "¥280/张", "待报价"],
          ["ABS 封边条", "90 米", "¥18/米", "待报价"],
          ["木作连接件", "80 个", "¥22/个", "待报价"],
        ],
        activity: [
          ["09-12 09:20", "张敏创建采购需求", "同步项目备料清单，等待供应商报价。"],
          ["09-12 10:05", "李强分派负责人", "要求 09-15 前完成首轮询价。"],
        ],
      },
      {
        id: "MJ-CG-2026-002",
        name: "智能实验台电气组件询价",
        supplier: "宁波智联电子",
        supplierShort: "宁波智联电子",
        items: "电源模块、控制面板、线束",
        itemCount: "3 类物料 · 86 件",
        stage: "quote",
        stageLabel: "询价比价",
        progress: 26,
        due: "2026-09-20",
        dueLabel: "剩 8 天",
        buyer: "赵倩",
        owner: "李强",
        action: "查看比价",
        tone: "progress",
        amount: "¥32,480",
        type: "零部件",
        warehouse: "余杭仓",
        note: "已收到 2 家供应商报价，重点比较交期和质保周期。",
        quoteDecision: "建议优先选择宁波智联电子：总价不是最低，但 7 天交付、质保 18 个月，且已做过同类电气组件配套，交付风险最低。待采购主管确认后进入下单。",
        quoteFlow: [
          ["09-11 09:20", "发起询价", "向宁波智联电子、杭州启明自动化、苏州线束工坊发送询价单，要求 09-12 16:00 前回传报价。"],
          ["09-11 14:32", "回收首家报价", "宁波智联电子提交含税报价 ¥32,480，承诺 7 天交付。"],
          ["09-12 08:45", "完成初步比价", "已收到 2 家报价，正在等待第三家供应商补充线束交付周期。"],
          ["09-12 10:30", "提交主管复核", "采购员建议选宁波智联电子，等待李强确认。"],
        ],
        quoteComparisons: [
          { supplier: "宁波智联电子", amount: "¥32,480", delivery: "7 天", payment: "月结 30 天", service: "18 个月质保", result: "推荐", note: "历史合作稳定，线束可随面板一起交付。", recommended: true },
          { supplier: "杭州启明自动化", amount: "¥31,860", delivery: "10 天", payment: "预付 30%", service: "12 个月质保", result: "备选", note: "价格最低，但控制面板需要重新开样确认。" },
          { supplier: "苏州线束工坊", amount: "¥33,200", delivery: "6 天", payment: "款到发货", service: "12 个月质保", result: "不建议", note: "交期快，但只覆盖线束，配套完整度不足。" },
        ],
        lines: [
          ["24V 电源模块", "24 个", "¥380/个", "已询价"],
          ["实验台控制面板", "24 个", "¥620/个", "比价中"],
          ["定制线束", "38 套", "¥240/套", "已询价"],
        ],
        activity: [
          ["09-11 14:32", "赵倩补充供应商报价", "已上传宁波智联电子报价单。"],
          ["09-12 08:45", "李强发起比价复核", "等待采购主管确认最低价与交期。"],
        ],
      },
      {
        id: "MJ-CG-2026-010",
        name: "创客课程传感器模块询价",
        supplier: "深圳拓普电子",
        supplierShort: "深圳拓普电子",
        items: "温湿度传感器、距离传感器、控制小板",
        itemCount: "3 类物料 · 360 件",
        stage: "quote",
        stageLabel: "询价比价",
        progress: 24,
        due: "2026-09-19",
        dueLabel: "剩 7 天",
        buyer: "张敏",
        owner: "李强",
        action: "查看比价",
        tone: "progress",
        amount: "¥21,960",
        type: "零部件",
        warehouse: "余杭仓",
        note: "销售任务单配套课程包需要快速补料，已向 3 家供应商发出询价，当前重点确认单价、现货数量和分批到货能力。",
        quoteDecision: "当前倾向深圳拓普电子：价格中等但 360 件均有现货，可拆成两批到货，能满足销售任务单交付。广州科创模块价格低但库存不足，需等二批生产。",
        quoteFlow: [
          ["09-12 09:00", "销售任务单转BOM拆料", "销售任务单采购需求已分派给张敏，要求当天完成首轮询价。"],
          ["09-12 09:35", "发送询价单", "向深圳拓普电子、广州科创模块、宁波智联电子发送标准询价模板。"],
          ["09-12 11:10", "确认现货情况", "深圳拓普电子确认 360 件可分两批发货，广州科创模块仅有 210 件现货。"],
          ["09-12 13:40", "形成比价建议", "已整理价格、库存、交期对比，等待主管确认推荐供应商。"],
        ],
        quoteComparisons: [
          { supplier: "深圳拓普电子", amount: "¥21,960", delivery: "2 批 · 3/5 天", payment: "月结 30 天", service: "12 个月质保", result: "推荐", note: "库存最完整，能覆盖本次销售订单交期。", recommended: true },
          { supplier: "广州科创模块", amount: "¥20,880", delivery: "首批 3 天，余量 12 天", payment: "预付 50%", service: "12 个月质保", result: "备选", note: "价格最低，但现货不足，存在延期风险。" },
          { supplier: "宁波智联电子", amount: "¥23,100", delivery: "6 天", payment: "月结 30 天", service: "18 个月质保", result: "备选", note: "售后最好，但报价偏高。" },
        ],
        lines: [
          ["温湿度传感器模块", "180 个", "¥42/个", "3 家报价"],
          ["超声波距离传感器", "120 个", "¥68/个", "3 家报价"],
          ["课程控制小板", "60 个", "¥104/个", "2 家报价"],
        ],
        activity: [
          ["09-12 09:00", "销售部提交紧急销售任务单", "关联销售任务单 ST-2026091206，要求 09-19 前首批到货。"],
          ["09-12 09:35", "张敏发起询价", "已发送标准询价模板，并要求供应商注明现货数量。"],
          ["09-12 13:40", "张敏提交比价建议", "推荐深圳拓普电子，等待采购主管确认。"],
        ],
      },
      {
        id: "MJ-CG-2026-011",
        name: "研发样机铝型材外协询价",
        supplier: "安吉精密制造",
        supplierShort: "安吉精密制造",
        items: "铝型材开孔、折弯件、表面处理",
        itemCount: "4 类物料 · 74 件",
        stage: "quote",
        stageLabel: "询价比价",
        progress: 30,
        due: "2026-09-24",
        dueLabel: "剩 12 天",
        buyer: "赵倩",
        owner: "李强",
        action: "查看比价",
        tone: "progress",
        amount: "¥39,780",
        type: "外协加工",
        warehouse: "研发仓",
        note: "研发样机对加工精度和表面处理一致性要求高，比价时不能只看价格，需要同时比较打样周期、返工承诺和工艺能力。",
        quoteDecision: "建议选择安吉精密制造：报价高于绍兴工艺 4.6%，但可提供首件检验报告和返工承诺，适合研发样机验证。待研发负责人确认技术附件后转下单。",
        quoteFlow: [
          ["09-11 15:10", "研发补充技术附件", "王芳上传 CAD 图纸、表面处理要求和首件检验标准。"],
          ["09-11 16:00", "发起外协询价", "赵倩向 3 家外协加工商发送图纸包和报价模板。"],
          ["09-12 10:20", "供应商技术澄清", "安吉精密制造要求确认两处开孔公差，研发已回复。"],
          ["09-12 14:05", "比价评审中", "采购、研发共同比较价格、加工周期和返工责任。"],
        ],
        quoteComparisons: [
          { supplier: "安吉精密制造", amount: "¥39,780", delivery: "8 天", payment: "验收后付款", service: "首件检验 + 返工承诺", result: "推荐", note: "工艺能力最匹配，能提供检测报告。", recommended: true },
          { supplier: "绍兴工艺加工", amount: "¥38,020", delivery: "10 天", payment: "预付 30%", service: "返工另计", result: "备选", note: "价格略低，但表面处理需外包。" },
          { supplier: "湖州精铝科技", amount: "¥41,300", delivery: "7 天", payment: "款到排产", service: "12 个月质保", result: "不建议", note: "交期较快，但付款条件不适合样机采购。" },
        ],
        lines: [
          ["铝型材开孔加工", "42 件", "¥360/件", "比价中"],
          ["铝板折弯件", "24 件", "¥520/件", "比价中"],
          ["阳极氧化处理", "1 批", "¥6,200/批", "需技术确认"],
          ["首件检测报告", "1 份", "¥2,460/份", "供应商承诺"],
        ],
        activity: [
          ["09-11 15:10", "王芳补充研发技术附件", "已上传 CAD 图纸、加工公差和表面处理要求。"],
          ["09-12 10:20", "安吉精密制造发起澄清", "两处开孔公差需研发确认后才能锁价。"],
          ["09-12 14:05", "赵倩组织比价评审", "采购与研发共同评估报价、交期和工艺风险。"],
        ],
      },
      {
        id: "MJ-CG-2026-003",
        name: "展厅样品柜板材采购",
        supplier: "嘉兴华木板材",
        supplierShort: "嘉兴华木板材",
        items: "生态板、烤漆板、背板",
        itemCount: "3 类物料 · 126 张",
        stage: "order",
        stageLabel: "采购合同",
        progress: 34,
        due: "2026-09-22",
        dueLabel: "剩 10 天",
        buyer: "刘洋",
        owner: "李强",
        action: "制作合同",
        tone: "progress",
        amount: "¥45,920",
        type: "原材料",
        warehouse: "临平仓",
        note: "价格已确认，等待采购员制作采购合同并提交订单审批。",
        lines: [
          ["白色生态板 18mm", "48 张", "¥365/张", "待下单"],
          ["浅灰烤漆板", "36 张", "¥520/张", "待下单"],
          ["背板 9mm", "42 张", "¥168/张", "待下单"],
        ],
        activity: [
          ["09-10 16:18", "刘洋完成价格确认", "供应商报价已锁定 3 个工作日。"],
          ["09-12 09:10", "系统生成合同提醒", "等待采购合同完成后提交订单审批。"],
        ],
      },
      {
        id: "MJ-CG-2026-004",
        name: "装配工位五金标准件采购",
        supplier: "绍兴精工五金",
        supplierShort: "绍兴精工五金",
        items: "螺丝、合页、滑轨、支撑件",
        itemCount: "8 类物料 · 1,240 件",
        stage: "placed",
        stageLabel: "订单审批",
        progress: 45,
        due: "2026-09-16",
        dueLabel: "剩 4 天",
        buyer: "张敏",
        owner: "陈楠",
        action: "订单审批",
        tone: "progress",
        amount: "¥12,680",
        type: "零部件",
        warehouse: "临平仓",
        note: "采购合同已生成，等待采购主管审批供应商、价格、数量、金额和付款规则。",
        lines: [
          ["缓冲合页", "240 个", "¥18/个", "已下单"],
          ["三节滑轨 450mm", "120 副", "¥46/副", "待发货"],
          ["M6 标准螺丝", "880 个", "¥2.2/个", "已发货"],
        ],
        activity: [
          ["09-09 11:20", "张敏生成采购订单", "采购合同 MJ-PO-0910 已发送供应商。"],
          ["09-12 08:25", "陈楠标记交期风险", "三节滑轨尚未回传明确发运时间。"],
        ],
      },
      {
        id: "MJ-CG-2026-005",
        name: "实验室台面板分批到货",
        supplier: "湖州恒源石材",
        supplierShort: "湖州恒源石材",
        items: "实心理化板台面、挡水条",
        itemCount: "2 类物料 · 58 件",
        stage: "arrival",
        stageLabel: "到货检验",
        progress: 58,
        due: "2026-09-14",
        dueLabel: "剩 2 天",
        buyer: "赵倩",
        owner: "周工",
        action: "到货检验",
        tone: "progress",
        amount: "¥68,400",
        type: "外协加工",
        warehouse: "余杭仓",
        note: "已到货 36 件，剩余 22 件预计明天上午到仓。",
        lines: [
          ["实心理化板台面", "36 件", "¥1,120/件", "已到货"],
          ["实心理化板台面", "22 件", "¥1,120/件", "运输中"],
          ["挡水条", "58 套", "¥68/套", "已到货"],
        ],
        activity: [
          ["09-11 15:42", "供应商上传发货单", "本批次物流单号 SF1234567890。"],
          ["09-12 10:16", "周工登记部分到货", "已清点 36 件，外观正常。"],
        ],
      },
      {
        id: "MJ-CG-2026-006",
        name: "创客套件塑胶件采购",
        supplier: "东阳新锐塑胶",
        supplierShort: "东阳新锐塑胶",
        items: "ABS 外壳、旋钮、透明罩",
        itemCount: "4 类物料 · 460 件",
        stage: "inspect",
        stageLabel: "到货检验",
        progress: 58,
        due: "2026-09-13",
        dueLabel: "明天到货",
        buyer: "刘洋",
        owner: "周工",
        action: "到货检验",
        tone: "progress",
        amount: "¥26,750",
        type: "零部件",
        warehouse: "临平仓",
        note: "数量已到齐，正在按抽检比例核验表面质量与颜色。",
        lines: [
          ["ABS 外壳", "180 个", "¥68/个", "到货检验"],
          ["调节旋钮", "180 个", "¥12/个", "到货检验"],
          ["透明防护罩", "100 个", "¥86/个", "待复核"],
        ],
        activity: [
          ["09-12 08:40", "周工开始到货验收", "按照 AQL 方案抽检 46 件。"],
          ["09-12 11:12", "发现 2 件色差", "已拍照记录，等待采购联系供应商处理。"],
        ],
      },
      {
        id: "MJ-CG-2026-007",
        name: "秋季项目辅材集中采购",
        supplier: "迈杰综合供应商",
        supplierShort: "迈杰综合供应商",
        items: "包装材料、标签、清洁耗材",
        itemCount: "12 类物料 · 3,200 件",
        stage: "warehouse",
        stageLabel: "采购入库",
        progress: 70,
        due: "2026-09-12",
        dueLabel: "今日到货",
        buyer: "张敏",
        owner: "周工",
        action: "采购入库",
        tone: "progress",
        amount: "¥9,840",
        type: "办公及耗材",
        warehouse: "余杭仓",
        note: "验收已完成，待仓库完成系统入库并关联项目领料单。",
        lines: [
          ["五层瓦楞纸箱", "600 个", "¥8.5/个", "待入库"],
          ["产品标签", "2,000 张", "¥0.8/张", "待入库"],
          ["防尘清洁布", "600 包", "¥3.6/包", "待入库"],
        ],
        activity: [
          ["09-12 09:02", "周工完成到货验收", "数量和包装均符合采购要求。"],
          ["09-12 09:30", "系统生成入库任务", "目标库位：A-03-02，等待仓库确认。"],
        ],
      },
      {
        id: "MJ-CG-2026-008",
        name: "数控加工外协件结算采购",
        supplier: "安吉精密制造",
        supplierShort: "安吉精密制造",
        items: "铝板折弯件、焊接支架",
        itemCount: "5 类物料 · 94 件",
        stage: "payment",
        stageLabel: "采购付款",
        progress: 80,
        due: "2026-09-10",
        dueLabel: "待付款",
        buyer: "赵倩",
        owner: "王会计",
        action: "去付款",
        tone: "done",
        amount: "¥54,260",
        type: "外协加工",
        warehouse: "余杭仓",
        note: "已完成入库，待财务核对合同、入库记录和付款申请后完成采购付款。",
        lines: [
          ["铝板折弯件", "62 件", "¥520/件", "已入库"],
          ["焊接支架", "32 件", "¥660/件", "已入库"],
          ["表面处理", "1 批", "¥6,000/批", "待付款"],
        ],
        activity: [
          ["09-11 16:20", "仓库完成入库", "入库单 RK2026091108 已关联采购单。"],
          ["09-12 08:52", "王会计收到发票", "等待采购与供应商对账确认。"],
        ],
      },
      {
        id: "MJ-CG-2026-009",
        name: "办公区耗材季度采购",
        supplier: "杭州优采商贸",
        supplierShort: "杭州优采商贸",
        items: "打印纸、文件夹、标签耗材",
        itemCount: "6 类物料 · 1,080 件",
        stage: "done",
        stageLabel: "已完成",
        progress: 100,
        due: "2026-09-06",
        dueLabel: "已完成",
        buyer: "刘洋",
        owner: "李强",
        action: "查看归档",
        tone: "done",
        amount: "¥6,380",
        type: "办公及耗材",
        warehouse: "行政仓",
        note: "已完成入库、对账和付款，采购资料已归档。",
        lines: [
          ["A4 打印纸", "80 箱", "¥198/箱", "已完成"],
          ["文件夹", "800 个", "¥3.6/个", "已完成"],
          ["标签耗材", "200 卷", "¥14/卷", "已完成"],
        ],
        activity: [
          ["09-06 09:10", "仓库完成入库", "采购数量与验收数量一致。"],
          ["09-09 14:26", "财务完成付款", "付款流水已回填，采购单完成归档。"],
        ],
      },
    ];
ctx.seededRequestMeta = [
      ["生产部", "陈楠", "生产部门耗材采购"],
      ["研发部", "王芳", "研发采购"],
      ["销售部", "周扬", "销售任务单采购"],
      ["研发部", "王芳", "研发采购"],
      ["销售部", "周扬", "销售任务单采购"],
      ["生产部", "陈楠", "生产部门耗材采购"],
      ["研发部", "王芳", "研发采购"],
      ["项目管理部", "赵倩", "销售任务单采购"],
      ["行政部", "刘雯", "行政办公采购"],
      ["生产部", "陈楠", "生产部门耗材采购"],
      ["行政部", "刘雯", "行政办公采购"],
    ];
ctx.seededDemandSources = [
      { sourceType: "备库需求", sourceNo: "BK-202610-001", sourceName: "实验室木作配件安全库存补充", sourceDueDate: "2026-09-23" },
      { sourceType: "研发项目", sourceNo: "RD-202609-018", sourceName: "智能实验台电气组件验证", sourceDueDate: "2026-09-25" },
      { sourceType: "销售任务单", sourceNo: "ST-2026091206", sourceName: "创客课程包销售任务单", shipmentDate: "2026-09-29", productionLeadDays: 7, reserveDays: 3 },
      { sourceType: "研发项目", sourceNo: "RD-202609-022", sourceName: "样机铝型材外协试制", sourceDueDate: "2026-09-29" },
      { sourceType: "销售任务单", sourceNo: "ST-2026090818", sourceName: "展厅样品柜销售任务单", shipmentDate: "2026-10-05", productionLeadDays: 9, reserveDays: 4 },
      { sourceType: "备库需求", sourceNo: "BK-202609-014", sourceName: "装配工位五金安全库存补充", sourceDueDate: "2026-09-21" },
      { sourceType: "研发项目", sourceNo: "RD-202609-026", sourceName: "创客套件塑胶件验证", sourceDueDate: "2026-09-19" },
      { sourceType: "销售任务单", sourceNo: "ST-2026090209", sourceName: "秋季项目销售任务单", shipmentDate: "2026-09-23", productionLeadDays: 7, reserveDays: 3 },
      { sourceType: "部门零星采购", sourceNo: "LS-202609-ADM-006", sourceName: "行政办公区季度耗材", sourceDueDate: "2026-09-14" },
      { sourceType: "备库需求", sourceNo: "BK-202609-021", sourceName: "数控加工外协件结算备库", sourceDueDate: "2026-09-15" },
      { sourceType: "部门零星采购", sourceNo: "LS-202609-ADM-009", sourceName: "办公区耗材季度采购", sourceDueDate: "2026-09-08" },
    ];
ctx.seededOrderAccountSets = [
      "mj",
      "baonuo",
      "zhixue",
      "youxue",
      "mj",
      "defeng",
      "dechang",
      "baonuo",
      "youxue",
      "defeng",
      "zhixue",
    ];
ctx.orders.forEach((order, index) => {
      const [requestDepartment, requester, demandType] = ctx.seededRequestMeta[index] || ctx.seededRequestMeta[0];
      const demandSource = ctx.seededDemandSources[index] || ctx.seededDemandSources[0];
      order.accountSetId = ctx.seededOrderAccountSets[index] || "mj";
      order.requestDepartment = requestDepartment;
      order.requester = requester;
      order.demandType = demandType;
      Object.assign(order, demandSource);
      order.detailMode = "remark";
      order.assignmentStatus = order.buyer ? "已指定采购员" : "待主管分配";
      order.taskPool = !order.buyer;
      order.expenseEntries = [];
      order.invoiceEntries = [];
    });
ctx.procurementTaskTickets = [
      {
        id: "CG-URGE-20260912001",
        orderId: "MJ-CG-2026-004",
        stepId: "placed",
        from: "李强",
        to: "陈总",
        content: "请确认三节滑轨交期风险及供应商发运时间。",
        dueDate: "2026-09-13",
        accountSetId: "defeng",
        createdAt: "2026-09-12 09:15",
        status: "open",
        completedAt: "",
        completedNote: "",
        files: [],
      },
      {
        id: "CG-URGE-20260911002",
        orderId: "MJ-CG-2026-006",
        stepId: "inspect",
        from: "陈总",
        to: "周工",
        content: "请补充创客套件塑胶件色差异常的验收结论，并同步采购处理意见。",
        dueDate: "2026-09-12",
        accountSetId: "baonuo",
        createdAt: "2026-09-11 16:40",
        status: "open",
        completedAt: "",
        completedNote: "",
        files: [],
      },
      {
        id: "CG-URGE-20260909001",
        orderId: "MJ-CG-2026-009",
        stepId: "payment",
        from: "王会计",
        to: "陈总",
        content: "办公区耗材采购已完成付款，请确认供应商往来记录已归档。",
        dueDate: "2026-09-10",
        accountSetId: "zhixue",
        createdAt: "2026-09-09 14:18",
        status: "done",
        completedAt: "2026-09-10 10:05",
        completedNote: "已核对付款流水并完成采购单归档。",
        files: [],
      },
    ];
ctx.purchaseExpenseTasks = [
      {
        id: "MJ-CGFY-20260912-001",
        category: "运输费用",
        amount: 1200,
        registeredAt: "2026-09-12",
        createdAt: "2026-09-12 09:32",
        createdBy: "李强",
        supplier: "安吉精密制造",
        accountSetId: "defeng",
        note: "供应商送货运输费，待按实际采购订单分摊。",
        allocations: [],
      },
      {
        id: "MJ-CGFY-20260911-002",
        category: "检测费用",
        amount: 780,
        registeredAt: "2026-09-11",
        createdAt: "2026-09-11 15:06",
        createdBy: "王会计",
        supplier: "湖州恒源石材",
        accountSetId: "dechang",
        note: "来料检测服务费，已关联本批次台面板采购。",
        doneAt: "2026-09-12",
        doneBy: "王会计",
        allocations: [
          {
            orderId: "MJ-CG-2026-005",
            orderName: "实验室台面板分批到货",
            supplier: "湖州恒源石材",
            buyer: "赵倩",
            category: "检测费用",
            amount: 780,
            time: "2026-09-12 10:20",
            by: "王会计",
          },
        ],
      },
      {
        id: "MJ-CGFY-20260910-003",
        category: "搬运费用",
        amount: 980,
        registeredAt: "2026-09-10",
        createdAt: "2026-09-10 17:18",
        createdBy: "张敏",
        supplier: "绍兴精工五金",
        accountSetId: "defeng",
        note: "第一批五金件入仓搬运费，剩余金额待继续分摊。",
        allocations: [
          {
            orderId: "MJ-CG-2026-004",
            orderName: "装配工位五金标准件采购",
            supplier: "绍兴精工五金",
            buyer: "张敏",
            category: "搬运费用",
            amount: 380,
            time: "2026-09-11 09:40",
            by: "张敏",
          },
        ],
      },
    ];
ctx.purchaseExpenseTasks.forEach(task => {
      (task.allocations || []).forEach(allocation => {
        const order = ctx.orders.find(item => item.id === allocation.orderId);
        if (!order) return;
        order.expenseEntries.push({
          id: `EXP-${task.id}-${allocation.orderId}`,
          taskId: task.id,
          subject: allocation.category || task.category,
          amount: Number(allocation.amount || 0),
          time: allocation.time || task.registeredAt,
          by: allocation.by || task.createdBy,
          note: task.note || "",
        });
      });
    });
ctx.purchaseInvoiceRecords = [
      {
        id: "MJ-JXFP-20260912-001",
        invoiceNo: "INV-CG-202609-001",
        supplier: "安吉精密制造",
        invoiceType: "增值税专用发票",
        invoiceDate: "2026-09-12",
        totalAmount: 30000,
        accountSetId: "defeng",
        note: "供应商先开具部分发票，后续继续补开并匹配剩余订单内容。",
        createdAt: "2026-09-12 14:30",
        createdBy: "王会计",
        allocations: [
          {
            orderId: "MJ-CG-2026-008",
            lineIndex: 0,
            amount: 18000,
            matchedAt: "2026-09-12 14:30",
            matchedBy: "王会计",
          },
        ],
      },
      {
        id: "MJ-JXFP-20260909-001",
        invoiceNo: "INV-CG-202609-000",
        supplier: "杭州优采商贸",
        invoiceType: "增值税普通发票",
        invoiceDate: "2026-09-09",
        totalAmount: 6380,
        accountSetId: "zhixue",
        note: "办公区耗材采购已完成进项发票匹配。",
        createdAt: "2026-09-09 15:18",
        createdBy: "王会计",
        allocations: [
          {
            orderId: "MJ-CG-2026-009",
            lineIndex: 0,
            amount: 3200,
            matchedAt: "2026-09-09 15:18",
            matchedBy: "王会计",
          },
          {
            orderId: "MJ-CG-2026-009",
            lineIndex: 1,
            amount: 3180,
            matchedAt: "2026-09-09 15:18",
            matchedBy: "王会计",
          },
        ],
      },
    ];
ctx.purchaseInvoiceRecords.forEach(record => {
      (record.allocations || []).forEach(allocation => {
        const order = ctx.orders.find(item => item.id === allocation.orderId);
        if (!order) return;
        order.invoiceEntries.push({
          id: `INV-${record.id}-${allocation.orderId}-${allocation.lineIndex}`,
          invoiceId: record.id,
          invoiceNo: record.invoiceNo,
          supplier: record.supplier,
          amount: Number(allocation.amount || 0),
          lineIndex: Number(allocation.lineIndex || 0),
          time: allocation.matchedAt || record.invoiceDate,
          by: allocation.matchedBy || record.createdBy,
          note: record.note || "",
        });
      });
    });
ctx.stageById = Object.fromEntries(ctx.stages.map(stage => [stage.id, stage]));
ctx.selectedAccountSet = "mj";
ctx.selectedRole = "manager";
ctx.selectedStage = "all";
ctx.selectedOrderId = ctx.orders[0].id;
ctx.selectedNodeId = ctx.procurementNodes[0].id;
ctx.nodeOperationState = {
      orderId: "",
      nodeId: "",
      context: "detail",
    };
ctx.purchaseOrderOperationOpenId = "";
ctx.detailOpen = false;
ctx.paymentResizeState = null;
ctx.purchaseExpenseResizeState = null;
ctx.purchaseInvoiceResizeState = null;
ctx.activeModule = "integrated_orders";
ctx.activeDetailTab = "summary";
ctx.settingsSearchTerm = "";
ctx.settingsActiveSection = "all";
ctx.settingsDirectoryCollapsed = (() => {
      try { return ctx.localStorage.getItem("mj-purchase-settings-directory-collapsed") === "true"; }
      catch (error) { return false; }
    })();
ctx.settingsPageTemplateId = ctx.appSettings.templates[0]?.id || "standard";
ctx.settingsDirty = false;
ctx.taskSystemState = {
      scope: "mine",
      status: "open",
      node: "all",
      person: "",
      personInput: "",
      query: "",
    };
ctx.taskModalState = {
      open: false,
      mode: "new",
      ticketId: "",
      orderId: "",
      stepId: "",
    };
ctx.collapsedPanels = new Set();
ctx.expandedPanels = new Set();
ctx.paymentCollapsedPanels = new Set();
ctx.purchaseExpenseCollapsedPanels = new Set();
ctx.purchaseInvoiceCollapsedPanels = new Set();
ctx.searchTerm = "";
ctx.comboboxRegistry = new Map();
ctx.paymentGridRatios = {
      top: [1, 1.05, 1.25],
      bottom: [1, 1, 1.2],
    };
ctx.purchaseExpenseGridRatios = {
      top: [1, 1.25],
      bottom: [1, 1.1],
    };
ctx.purchaseInvoiceGridRatios = {
      top: [1, 1.25],
      bottom: [1.1, 1],
    };
ctx.purchaseExpenseState = {
      selectedTaskId: "MJ-CGFY-20260912-001",
      buyer: "",
      buyerInput: "",
      supplier: "",
      supplierInput: "",
      orderSearch: "",
      selectedOrderIds: [],
      allocationAmounts: {},
      doneRange: "month",
      doneSearch: "",
      statsCategory: "all",
      statsBuyer: "",
      statsBuyerInput: "",
      statsSupplier: "",
      statsSupplierInput: "",
      statsRange: "month",
    };
ctx.purchaseInvoiceState = {
      selectedInvoiceId: "",
      supplier: "",
      supplierInput: "",
      orderSearch: "",
      selectedOrderIds: [],
      expandedOrderIds: [],
      selectedLineKeys: [],
      allocationAmounts: {},
      invoiceType: ctx.appSettings.invoiceTypes[0] || "增值税专用发票",
      invoiceNo: "",
      invoiceDate: "2026-09-12",
      invoiceAmount: "",
      note: "",
      recordStatus: "all",
      recordSearch: "",
      doneRange: "month",
      statsSupplier: "",
      statsSupplierInput: "",
      statsRange: "month",
      statsStatus: "all",
    };
ctx.supplierSidebarCollapsed = (() => {
      try { return ctx.localStorage.getItem('mj-purchase-supplier-sidebar-collapsed') === 'true'; }
      catch (error) { return false; }
    })();
ctx.supplierRelationState = {
      query: "",
      selectedSupplier: "",
      startDate: "",
      endDate: "",
      tab: "overview",
      cooperation: "all",
      settlementFilter: "",
      recordType: "all",
      datePreset: "all",
      expandedSections: { summary: false },
      nodeOrderId: "",
      nodeStageIndex: 0,
    };
ctx.paymentState = {
      tab: "order",
      supplier: "",
      supplierInput: "",
      selectedCandidateIds: ["MJ-CG-2026-008"],
      candidateIds: ["MJ-CG-2026-008"],
      selectedOrderIds: [],
      amountByOrder: {},
      paymentMethod: "银行转账",
      account: "供应商对公账户",
      note: "",
      nonOrderSupplier: "",
      nonOrderSupplierInput: "",
      nonOrderSubject: "非采购事项付款",
      nonOrderAmount: "",
      nonOrderMethod: "银行转账",
      nonOrderAccount: "供应商对公账户",
      nonOrderNote: "",
      doneRange: "month",
      doneSupplier: "",
      queryScope: "all",
      queryBuyer: "",
      queryBuyerInput: "",
      querySupplier: "",
      querySupplierInput: "",
      queryRange: "month",
      requests: [
        {
          id: "MJ-FK-2026-001",
          kind: "order",
          orderIds: ["MJ-CG-2026-008"],
          supplier: "安吉精密制造",
          buyer: "赵倩",
          requester: "赵倩",
          amount: 18000,
          paymentMethod: "银行转账",
          account: "供应商对公账户",
          accountSetId: "defeng",
          note: "已完成入库与对账，首批付款正在财务审核。",
          status: "running",
          requestDate: "2026-09-11",
          financeDate: "",
          voucher: "",
        },
      ],
      records: [
        {
          id: "MJ-FK-2026-000",
          kind: "order",
          orderIds: ["MJ-CG-2026-009"],
          supplier: "杭州优采商贸",
          buyer: "刘洋",
          amount: 6380,
          paymentMethod: "银行转账",
          account: "供应商对公账户",
          accountSetId: "zhixue",
          note: "办公区耗材季度采购尾款。",
          paymentDate: "2026-09-09",
          voucher: "PAY-20260909-018",
        },
      ],
    };
ctx.paymentBoard = ctx.document.getElementById("paymentBoard");
ctx.invoiceBoard = ctx.document.getElementById("invoiceBoard");
ctx.expenseBoard = ctx.document.getElementById("expenseBoard");
ctx.supplierBoard = ctx.document.getElementById("supplierBoard");
ctx.taskBoard = ctx.document.getElementById("taskBoard");
ctx.settingsBoard = ctx.document.getElementById("settingsBoard");
ctx.breadcrumbTrail = ctx.document.getElementById("breadcrumbTrail");
ctx.detailBody = ctx.document.getElementById("detailBody");
ctx.searchInput = ctx.document.getElementById("searchInput");
ctx.pageTitle = ctx.document.getElementById("pageTitle");
ctx.viewSubtitle = ctx.document.getElementById("viewSubtitle");
ctx.requestSupplier = ctx.document.getElementById("requestSupplier");
ctx.requestBuyer = ctx.document.getElementById("requestBuyer");
ctx.requestType = ctx.document.getElementById("requestType");
ctx.requestDepartment = ctx.document.getElementById("requestDepartment");
ctx.requestPerson = ctx.document.getElementById("requestPerson");
ctx.requestDemandType = ctx.document.getElementById("requestDemandType");
ctx.requestTemplate = ctx.document.getElementById("requestTemplate");
ctx.requestLineEditor = ctx.document.getElementById("requestLineEditor");
ctx.settingsTemplate = ctx.document.getElementById("settingsTemplate");
ctx.settingsTemplateName = ctx.document.getElementById("settingsTemplateName");
ctx.settingsTemplateColumns = ctx.document.getElementById("settingsTemplateColumns");
ctx.settingsDemandTypes = ctx.document.getElementById("settingsDemandTypes");
ctx.settingsPurchaseExpenseCategories = ctx.document.getElementById("settingsPurchaseExpenseCategories");
ctx.assignBuyer = ctx.document.getElementById("assignBuyer");
ctx.paymentTaskModal = ctx.document.getElementById("paymentTaskModal");
ctx.paymentTaskBody = ctx.document.getElementById("paymentTaskBody");
ctx.paymentTaskTitle = ctx.document.getElementById("paymentTaskModalTitle");
ctx.paymentTaskSubtitle = ctx.document.getElementById("paymentTaskModalSubtitle");
ctx.purchaseExpenseModal = ctx.document.getElementById("purchaseExpenseModal");
ctx.purchaseExpenseCategory = ctx.document.getElementById("purchaseExpenseCategory");
ctx.purchaseExpenseDate = ctx.document.getElementById("purchaseExpenseDate");
ctx.purchaseExpenseAmount = ctx.document.getElementById("purchaseExpenseAmount");
ctx.purchaseExpenseCreatedBy = ctx.document.getElementById("purchaseExpenseCreatedBy");
ctx.purchaseExpenseNote = ctx.document.getElementById("purchaseExpenseNote");
ctx.taskModal = ctx.document.getElementById("taskModal");
ctx.taskModalBody = ctx.document.getElementById("taskModalBody");
ctx.taskModalTitle = ctx.document.getElementById("taskModalTitle");
ctx.taskModalSubtitle = ctx.document.getElementById("taskModalSubtitle");
ctx.taskModalSubmit = ctx.document.getElementById("taskModalSubmit");
ctx.nodeOperationModal = ctx.document.getElementById("nodeOperationModal");
ctx.nodeOperationModalBody = ctx.document.getElementById("nodeOperationModalBody");
ctx.nodeOperationModalTitle = ctx.document.getElementById("nodeOperationModalTitle");
ctx.nodeOperationModalSubtitle = ctx.document.getElementById("nodeOperationModalSubtitle");
ctx.nodeOperationFooterNote = ctx.document.getElementById("nodeOperationFooterNote");
ctx.nodeOperationSave = ctx.document.getElementById("nodeOperationSave");
ctx.supplierOrderDetailModal = ctx.document.getElementById("supplierOrderDetailModal");
ctx.supplierOrderDetailTitle = ctx.document.getElementById("supplierOrderDetailTitle");
ctx.supplierOrderDetailSubtitle = ctx.document.getElementById("supplierOrderDetailSubtitle");
ctx.supplierOrderDetailBody = ctx.document.getElementById("supplierOrderDetailBody");
ctx.activePaymentTaskId = "";
ctx.purchaseOrderOperationActions = [
      { key: "priceConfirmed", label: "确认价格" },
      { key: "poGenerated", label: "生成采购单" },
      { key: "sentSupplier", label: "发送供应商" },
      { key: "supplierConfirmed", label: "供应商确认" },
      { key: "exception", label: "异常协调" },
    ];
ctx.purchaseOrderHistory = [
      { supplier: "杭州启智装备有限公司", name: "教师演示成品包", unit: "套", price: 580 },
      { supplier: "宁波科教设备厂", name: "标准成品箱", unit: "套", price: 420 },
      { supplier: "绍兴未来教育装备", name: "创客工具成品包", unit: "套", price: 735 },
      { supplier: "宁波精密五金厂", name: "折弯钣金支架", code: "BJ-104", unit: "件", price: 18 },
      { supplier: "余姚金属加工厂", name: "折弯钣金支架", code: "BJ-104", unit: "件", price: 19.2 },
      { supplier: "杭州钣金供应链", name: "折弯钣金支架", code: "BJ-104", unit: "件", price: 17.6 },
      { supplier: "嘉兴线束科技", name: "传感器连接线束", code: "PT-201", unit: "根", price: 6.5 },
      { supplier: "宁波线束厂", name: "传感器连接线束", code: "PT-201", unit: "根", price: 6.8 },
      { supplier: "苏州电子线缆", name: "传感器连接线束", code: "PT-201", unit: "根", price: 6.35 },
      { supplier: "杭州包装制品厂", name: "包装辅料包", code: "PT-202", unit: "套", price: 9.8 },
      { supplier: "绍兴包装材料", name: "包装辅料包", code: "PT-202", unit: "套", price: 10.2 },
      { supplier: "嘉兴纸塑包装", name: "包装辅料包", code: "PT-202", unit: "套", price: 9.5 },
      { supplier: "浙江结构件供应链", name: "结构件组件", code: "MD-102", unit: "套", price: 72 },
      { supplier: "宁波结构件厂", name: "结构件组件", code: "MD-102", unit: "套", price: 70.5 },
      { supplier: "湖州五金结构", name: "结构件组件", code: "MD-102", unit: "套", price: 73.8 },
      { supplier: "杭州森工木业", name: "桦木多层板 18mm", unit: "张", price: 280 },
      { supplier: "杭州森工木业", name: "ABS 封边条", unit: "米", price: 18 },
      { supplier: "杭州森工木业", name: "木作连接件", unit: "个", price: 22 },
      { supplier: "嘉兴华木板材", name: "白色生态板 18mm", unit: "张", price: 365 },
      { supplier: "嘉兴华木板材", name: "浅灰烤漆板", unit: "张", price: 520 },
      { supplier: "嘉兴华木板材", name: "背板 9mm", unit: "张", price: 168 },
    ];
ctx.procurementPaymentStorageKey = "mj-procurement-payments-v22";
ctx.procurementPaymentSavedState = { requests: [], records: [] };
ctx.ppView = { status: "all", buyer: "", buyerQuery: "", query: "", invoiceOnly: false };
ctx.ppDraft = null;
ctx.ppCents = value => Math.round(Number(value || 0) * 100);
ctx.ppMoney = value => ctx.formatPaymentAmount(value);
ctx.ppScenarios = {
      prepay: { label: "预付", hint: "货到前付款 · 采购订单", guide: "向财务提供采购订单，财务按采购订单编号付款。收到发票后，在本采购单补交发票。" },
      payable: { label: "应付", hint: "货到后付款 · 采购发票", guide: "货到后申请付款，须提供采购发票及发票编号，供财务核对。" },
    };
ctx.fmInvoiceExampleSeed = {"version":1,"orders":[{"id":"DEMO-CG-202610-001","contractNumber":"DEMO-CG-202610-001","name":"仓库折叠架、堆垛架采购（示例）","supplier":"东莞市牛力物流机械设备有限公司","supplierShort":"牛力物流机械","items":"折叠架、堆垛架","itemCount":"2 类物料","stage":"payment","stageLabel":"采购付款","progress":80,"due":"2026-10-15","dueLabel":"待付款","buyer":"张敏","owner":"王会计","action":"去付款","tone":"progress","amount":"¥1,674.00","type":"仓储设备","warehouse":"余杭仓","accountSetId":"mj","isDemo":true,"note":"示例采购单，用于演示发票归属；已审批并完成到货入库。","lines":[["折叠架 1000×1200×1170","2 件","¥430.00/件","已入库"],["堆垛架 1200×1200×1200","2 件","¥407.00/件","已入库"]],"activity":[["10-12 10:00","示例入库","采购内容与发票逐项对应。"]],"requestDepartment":"仓储部","requester":"张敏","demandType":"仓储设备采购","sourceType":"备库需求","sourceNo":"DEMO-BK-202610-001","sourceName":"仓库折叠架、堆垛架采购（示例）","detailMode":"remark","assignmentStatus":"已指定采购员","taskPool":false,"invoiceEntries":[],"expenseEntries":[],"warehouseEntries":[{"warehouseNo":"DEMO-RK-20261012-001"}]},{"id":"DEMO-CG-202610-002","contractNumber":"DEMO-CG-202610-002","name":"仓库折叠周转架补充采购（示例）","supplier":"东莞市牛力物流机械设备有限公司","supplierShort":"牛力物流机械","items":"折叠周转架","itemCount":"1 类物料","stage":"payment","stageLabel":"采购付款","progress":80,"due":"2026-10-15","dueLabel":"待付款","buyer":"张敏","owner":"王会计","action":"去付款","tone":"progress","amount":"¥4,520.00","type":"仓储设备","warehouse":"余杭仓","accountSetId":"mj","isDemo":true,"note":"示例采购单，用于演示发票归属；已审批并完成到货入库。","lines":[["折叠周转架 1200×1000×1200","4 件","¥1130.00/件","已入库"]],"activity":[["10-12 10:00","示例入库","采购内容与发票逐项对应。"]],"requestDepartment":"仓储部","requester":"张敏","demandType":"仓储设备采购","sourceType":"备库需求","sourceNo":"DEMO-BK-202610-002","sourceName":"仓库折叠周转架补充采购（示例）","detailMode":"remark","assignmentStatus":"已指定采购员","taskPool":false,"invoiceEntries":[],"expenseEntries":[],"warehouseEntries":[{"warehouseNo":"DEMO-RK-20261012-002"}]},{"id":"DEMO-CG-202610-003","contractNumber":"DEMO-CG-202610-003","name":"一号仓折叠架、堆垛架采购（示例）","supplier":"东莞市牛力物流机械设备有限公司","supplierShort":"牛力物流机械","items":"折叠架、堆垛架","itemCount":"2 类物料","stage":"payment","stageLabel":"采购付款","progress":80,"due":"2026-10-15","dueLabel":"待付款","buyer":"张敏","owner":"王会计","action":"去付款","tone":"progress","amount":"¥1,674.00","type":"仓储设备","warehouse":"余杭仓","accountSetId":"mj","isDemo":true,"note":"示例采购单，用于演示发票归属；已审批并完成到货入库。","lines":[["折叠架 1000×1200×1170","2 件","¥430.00/件","已入库"],["堆垛架 1200×1200×1200","2 件","¥407.00/件","已入库"]],"activity":[["10-12 10:00","示例入库","采购内容与发票逐项对应。"]],"requestDepartment":"仓储部","requester":"张敏","demandType":"仓储设备采购","sourceType":"备库需求","sourceNo":"DEMO-BK-202610-003","sourceName":"一号仓折叠架、堆垛架采购（示例）","detailMode":"remark","assignmentStatus":"已指定采购员","taskPool":false,"invoiceEntries":[],"expenseEntries":[],"warehouseEntries":[{"warehouseNo":"DEMO-RK-20261012-003"}]},{"id":"DEMO-CG-202610-004","contractNumber":"DEMO-CG-202610-004","name":"二号仓折叠架、堆垛架采购（示例）","supplier":"东莞市牛力物流机械设备有限公司","supplierShort":"牛力物流机械","items":"折叠架、堆垛架","itemCount":"2 类物料","stage":"payment","stageLabel":"采购付款","progress":80,"due":"2026-10-15","dueLabel":"待付款","buyer":"张敏","owner":"王会计","action":"去付款","tone":"progress","amount":"¥1,674.00","type":"仓储设备","warehouse":"余杭仓","accountSetId":"mj","isDemo":true,"note":"示例采购单，用于演示发票归属；已审批并完成到货入库。","lines":[["折叠架 1000×1200×1170","2 件","¥430.00/件","已入库"],["堆垛架 1200×1200×1200","2 件","¥407.00/件","已入库"]],"activity":[["10-12 10:00","示例入库","采购内容与发票逐项对应。"]],"requestDepartment":"仓储部","requester":"张敏","demandType":"仓储设备采购","sourceType":"备库需求","sourceNo":"DEMO-BK-202610-004","sourceName":"二号仓折叠架、堆垛架采购（示例）","detailMode":"remark","assignmentStatus":"已指定采购员","taskPool":false,"invoiceEntries":[],"expenseEntries":[],"warehouseEntries":[{"warehouseNo":"DEMO-RK-20261012-004"}]}],"invoices":[{"id":"DEMO-JXFP-202610-001","invoiceNo":"26442000011638472866","supplier":"东莞市牛力物流机械设备有限公司","supplierTaxId":"91441900MA52REKG17","buyerName":"杭州迈杰教育科技有限公司","buyerTaxId":"91330110685829101A","invoiceType":"增值税专用发票","invoiceDate":"2026-10-12","totalAmount":1674,"netAmount":1481.41,"taxAmount":192.59,"invoiceItems":[{"name":"折叠架","specification":"1000×1200×1170","quantity":2,"unit":"件","unitPrice":380.530973451327,"netAmount":761.06,"taxRate":13,"taxAmount":98.94,"grossAmount":860},{"name":"堆垛架","specification":"1200×1200×1200","quantity":2,"unit":"件","unitPrice":360.176991150443,"netAmount":720.35,"taxRate":13,"taxAmount":93.65,"grossAmount":814}],"purpose":"goods","accountSetId":"mj","note":"示例数据：采购单关联用于演示，请按实际采购资料确认。","createdAt":"2026-10-13 09:01","createdBy":"张敏","links":[{"kind":"order","rowKey":"order:DEMO-CG-202610-001","orderId":"DEMO-CG-202610-001","contractNumber":"DEMO-CG-202610-001","orderName":"仓库折叠架、堆垛架采购（示例）","amount":1674}],"allocations":[],"originalFiles":[{"name":"电子发票-26442000011638472866-参考票面.png","type":"image/png","size":84390,"data":"data:image/png;base64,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"}],"isDemo":true,"entryMode":"reference","status":"draft"},{"id":"DEMO-JXFP-202610-002","invoiceNo":"DEMO-FP-202610-002","supplier":"东莞市牛力物流机械设备有限公司","supplierTaxId":"91441900MA52REKG17","buyerName":"杭州迈杰教育科技有限公司","buyerTaxId":"91330110685829101A","invoiceType":"增值税普通发票","invoiceDate":"2026-10-12","totalAmount":2260,"netAmount":2000,"taxAmount":260,"invoiceItems":[{"name":"折叠周转架（第一批）","specification":"1200×1000×1200","quantity":2,"unit":"件","unitPrice":1000,"netAmount":2000,"taxRate":13,"taxAmount":260,"grossAmount":2260}],"purpose":"goods","accountSetId":"mj","note":"模拟手动录入的发票，已关联订单；付款前补充发票原件。","createdAt":"2026-10-13 09:02","createdBy":"张敏","links":[{"kind":"order","rowKey":"order:DEMO-CG-202610-002","orderId":"DEMO-CG-202610-002","contractNumber":"DEMO-CG-202610-002","orderName":"仓库折叠周转架补充采购（示例）","amount":2260}],"allocations":[],"originalFiles":[],"isDemo":true,"entryMode":"manual","status":"draft"},{"id":"DEMO-JXFP-202610-003","invoiceNo":"DEMO-FP-202610-003","supplier":"东莞市牛力物流机械设备有限公司","supplierTaxId":"91441900MA52REKG17","buyerName":"杭州迈杰教育科技有限公司","buyerTaxId":"91330110685829101A","invoiceType":"增值税普通发票","invoiceDate":"2026-10-12","totalAmount":2260,"netAmount":2000,"taxAmount":260,"invoiceItems":[{"name":"折叠周转架（第二批）","specification":"1200×1000×1200","quantity":2,"unit":"件","unitPrice":1000,"netAmount":2000,"taxRate":13,"taxAmount":260,"grossAmount":2260}],"purpose":"goods","accountSetId":"mj","note":"模拟手动录入的发票，已关联订单；付款前补充发票原件。","createdAt":"2026-10-13 09:03","createdBy":"张敏","links":[{"kind":"order","rowKey":"order:DEMO-CG-202610-002","orderId":"DEMO-CG-202610-002","contractNumber":"DEMO-CG-202610-002","orderName":"仓库折叠周转架补充采购（示例）","amount":2260}],"allocations":[],"originalFiles":[],"isDemo":true,"entryMode":"manual","status":"draft"},{"id":"DEMO-JXFP-202610-004","invoiceNo":"DEMO-FP-202610-004","supplier":"东莞市牛力物流机械设备有限公司","supplierTaxId":"91441900MA52REKG17","buyerName":"杭州迈杰教育科技有限公司","buyerTaxId":"91330110685829101A","invoiceType":"增值税普通发票","invoiceDate":"2026-10-12","totalAmount":3348,"netAmount":2962.82,"taxAmount":385.18,"invoiceItems":[{"name":"折叠架","specification":"1000×1200×1170","quantity":4,"unit":"件","unitPrice":380.530973451327,"netAmount":1522.12,"taxRate":13,"taxAmount":197.88,"grossAmount":1720},{"name":"堆垛架","specification":"1200×1200×1200","quantity":4,"unit":"件","unitPrice":360.176991150443,"netAmount":1440.7,"taxRate":13,"taxAmount":187.3,"grossAmount":1628}],"purpose":"goods","accountSetId":"mj","note":"模拟手动录入的发票，已关联订单；付款前补充发票原件。","createdAt":"2026-10-13 09:04","createdBy":"张敏","links":[{"kind":"order","rowKey":"order:DEMO-CG-202610-003","orderId":"DEMO-CG-202610-003","contractNumber":"DEMO-CG-202610-003","orderName":"一号仓折叠架、堆垛架采购（示例）","amount":1674},{"kind":"order","rowKey":"order:DEMO-CG-202610-004","orderId":"DEMO-CG-202610-004","contractNumber":"DEMO-CG-202610-004","orderName":"二号仓折叠架、堆垛架采购（示例）","amount":1674}],"allocations":[],"originalFiles":[],"isDemo":true,"entryMode":"manual","status":"draft"},{"id":"DEMO-JXFP-202610-005","invoiceNo":"DEMO-FP-202610-005","supplier":"杭州捷达运输服务有限公司（示例）","supplierTaxId":"示例服务商税号待补充","buyerName":"杭州迈杰教育科技有限公司","buyerTaxId":"91330110685829101A","invoiceType":"增值税普通发票","invoiceDate":"2026-10-12","totalAmount":300,"netAmount":283.02,"taxAmount":16.98,"invoiceItems":[{"name":"货物运输服务","specification":"周转架送仓","quantity":1,"unit":"次","unitPrice":283.02,"netAmount":283.02,"taxRate":6,"taxAmount":16.98,"grossAmount":300}],"purpose":"expense","accountSetId":"mj","note":"模拟手动录入的发票，已关联订单；付款前补充发票原件。","createdAt":"2026-10-13 09:05","createdBy":"张敏","links":[{"kind":"expense","expenseId":"DEMO-CGFY-202610-001","amount":300}],"allocations":[],"originalFiles":[],"isDemo":true,"entryMode":"manual","status":"draft"},{"id":"DEMO-JXFP-202610-006","invoiceNo":"DEMO-FP-202610-006","supplier":"杭州顺力装卸服务部（示例）","supplierTaxId":"示例服务商税号待补充","buyerName":"杭州迈杰教育科技有限公司","buyerTaxId":"91330110685829101A","invoiceType":"增值税普通发票","invoiceDate":"2026-10-12","totalAmount":100,"netAmount":94.34,"taxAmount":5.66,"invoiceItems":[{"name":"卸货服务","specification":"仓库周转架卸货","quantity":1,"unit":"次","unitPrice":94.34,"netAmount":94.34,"taxRate":6,"taxAmount":5.66,"grossAmount":100}],"purpose":"expense","accountSetId":"mj","note":"模拟手动录入的发票，已关联订单；付款前补充发票原件。","createdAt":"2026-10-13 09:06","createdBy":"张敏","links":[{"kind":"expense","expenseId":"DEMO-CGFY-202610-002","amount":100}],"allocations":[],"originalFiles":[],"isDemo":true,"entryMode":"manual","status":"draft"}],"expenses":[{"id":"DEMO-CGFY-202610-001","category":"运输费用","supplier":"杭州捷达运输服务有限公司（示例）","amount":300,"accountSetId":"mj","createdAt":"2026-10-13 09:00","createdBy":"张敏","registeredAt":"2026-10-12","note":"本示例采购单的辅费，独立付款给服务商。","account":"示例服务商对公账户","bank":"","settlement":"现付","paymentMethod":"银行转账","isDemo":true,"allocations":[{"rowKey":"order:DEMO-CG-202610-001","orderId":"DEMO-CG-202610-001","contractNumber":"DEMO-CG-202610-001","orderName":"仓库折叠架、堆垛架采购（示例）","supplier":"东莞市牛力物流机械设备有限公司","buyer":"张敏","amount":300}]},{"id":"DEMO-CGFY-202610-002","category":"卸货费用","supplier":"杭州顺力装卸服务部（示例）","amount":100,"accountSetId":"mj","createdAt":"2026-10-13 09:00","createdBy":"张敏","registeredAt":"2026-10-12","note":"本示例采购单的辅费，独立付款给服务商。","account":"示例服务商对公账户","bank":"","settlement":"现付","paymentMethod":"银行转账","isDemo":true,"allocations":[{"rowKey":"order:DEMO-CG-202610-001","orderId":"DEMO-CG-202610-001","contractNumber":"DEMO-CG-202610-001","orderName":"仓库折叠架、堆垛架采购（示例）","supplier":"东莞市牛力物流机械设备有限公司","buyer":"张敏","amount":100}]}]};
ctx.fmView = { invoiceQuery:"", supplier:"", invoiceStatus:"all", expenseQuery:"", expenseStatus:"all" };
ctx.fmSources = ["integrated-purchase", "procurement-table", "procurement-expense"];
ctx.fmTarget = link => link.kind === "expense" ? `expense:${link.expenseId}` : link.rowKey;
ctx.fmSum = list => list.reduce((sum,item) => sum + ctx.ppCents(item.amount),0) / 100;
ctx.fmScopedInvoices = () => ctx.purchaseInvoiceRecords.filter(ctx.purchaseInvoiceRecordInCurrentAccount).filter(item=>item.status!=="void");
ctx.fmScopedExpenses = () => ctx.purchaseExpenseTasks.filter(ctx.purchaseRecordInCurrentAccount).filter(item=>item.status!=="void");
ctx.fmInvoice = id => ctx.purchaseInvoiceRecords.find(item => item.id === id);
ctx.fmExpense = id => ctx.purchaseExpenseTasks.find(item => item.id === id);
ctx.fmAllPayments = () => typeof ctx.scEffectivePayments === 'function' ? ctx.scEffectivePayments() : [...ctx.paymentState.requests, ...ctx.paymentState.records.filter(record => !ctx.paymentState.requests.some(request => request.id === record.id))];
ctx.fmRowRequests = row => [...ctx.ppRequests(row),...ctx.fmAllPayments().filter(item=>item.kind==="expense"&&item.expenseRowKey===row.rowKey&&ctx.purchaseRecordInCurrentAccount(item))];
ctx.fmError = (form,error) => { const box=form.querySelector(".pp-error"); box.textContent=error.message || String(error); box.hidden=false; };
ctx.fmValidAmount = value => Number.isFinite(Number(value)) && Number(value)>0 && Math.abs(Number(value)*100-ctx.ppCents(value))<0.000001;
ctx.fmValidDate = value => /^\d{4}-\d{2}-\d{2}$/.test(value || "") && Number.isFinite(Date.parse(value)) && new Date(value).toISOString().slice(0,10) === value;
ctx.fmInvoiceExampleVersion = 0;
ctx.fmPreviousHistory = ctx.ppOpenHistory;
ctx.ppOpenHistory=function(rowKey){
      ctx.fmPreviousHistory(rowKey);const row=ctx.ppAllRows().find(r=>r.rowKey===rowKey);if(!row)return;
      const dialog=ctx.document.getElementById("purchasePaymentDialog"),body=dialog.querySelector(".pp-dialog-body"),requests=[...ctx.ppRequests(row),...ctx.fmAllPayments().filter(item=>item.kind==="expense"&&item.expenseRowKey===rowKey&&ctx.purchaseRecordInCurrentAccount(item))];
      const section=ctx.document.createElement("section");section.className="fm-section";section.innerHTML=`<h4>货款、辅费及发票资料</h4>${requests.map(item=>`<div class="fm-audit"><strong>${ctx.escapeHtml(item.paymentPurpose==="expense"?ctx.fmExpense(item.expenseId)?.category||"辅费":"货款")} · ${ctx.escapeHtml(item.supplier)} · ${ctx.ppMoney(item.amount)}</strong><br>${ctx.escapeHtml(item.id)} · ${ctx.escapeHtml(ctx.paymentStatusLabel(item.status||"done"))}${item.batchId?`<br>同批 ${ctx.escapeHtml(item.batchId)} · 合计 ${ctx.ppMoney(item.batchTotal)}`:""}<br>发票：${ctx.escapeHtml(ctx.fmPaymentInvoiceStatus(item))}<div class="fm-file-links">${(item.invoiceIds||[]).map(id=>`<button type="button" class="pp-link" data-fm-preview="${ctx.escapeHtml(id)}">${ctx.escapeHtml(ctx.fmInvoice(id)?.invoiceNo||id)} · 原件</button>`).join("")}</div></div>`).join("")||"暂无申请"}`;body.append(section);ctx.fmBindPreview(section);
    };
ctx.fmPreviousTaskModal = ctx.openPaymentTaskModal;
ctx.openPaymentTaskModal=function(id){
      const task=ctx.paymentState.requests.find(r=>r.id===id);if(!task)return;
      if(ctx.fmSources.includes(task.sourceType)&&!["finance","manager"].includes(ctx.selectedRole)){ctx.showToast("付款登记由财务处理。");return;}
      ctx.fmPreviousTaskModal(id);if(!ctx.fmSources.includes(task.sourceType))return;
      const files=ctx.fmEvidenceAttachments(task),section=ctx.document.createElement("section");section.className="fm-section";section.innerHTML=`<h4>${task.kind==="expense"?"辅费":"货款"}资料 / 收款方 ${ctx.escapeHtml(task.supplier)}</h4><p>${task.batchId?`同批申请 ${ctx.escapeHtml(task.batchId)} · 合计 ${ctx.ppMoney(task.batchTotal)}<br>`:""}采购单 ${ctx.escapeHtml(task.contractNumber)} · 入库单 ${ctx.escapeHtml(task.warehouseNo||"未提供")}<br>发票：${ctx.escapeHtml(ctx.fmPaymentInvoiceStatus(task))}</p><div class="fm-file-links">${(task.invoiceIds||[]).map(invoiceId=>`<button type="button" class="pp-link" data-fm-preview="${ctx.escapeHtml(invoiceId)}">${ctx.escapeHtml(ctx.fmInvoice(invoiceId)?.invoiceNo||invoiceId)} · 原件</button>`).join("")}${files.map((file,index)=>`<button type="button" class="pp-link" data-fm-evidence="${index}">下载 ${ctx.escapeHtml(file.name)}</button>`).join("")}</div>`;
      ctx.paymentTaskBody.prepend(section);ctx.fmBindPreview(section);section.querySelectorAll("[data-fm-evidence]").forEach(b=>ctx.handle(b, 'onclick', ()=>{const file=files[Number(b.dataset.fmEvidence)],a=ctx.document.createElement("a");a.href=file.data;a.download=file.name;a.click();}));
    };
ctx.window.mjProcurementPayments = { query:ctx.procurementPaymentSummary, submit:ctx.submitProcurementPayment, submitBatch:ctx.submitProcurementPaymentBatch };
}
