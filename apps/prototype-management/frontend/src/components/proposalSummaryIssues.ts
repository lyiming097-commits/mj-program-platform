export const proposalIssueCategories = {
  functional_issue: '功能异常',
  usability: '操作体验',
  interface_copy: '界面与文案',
  feature_rule: '新增需求与规则调整',
  irrelevant: '无用提议',
};

type Category = keyof typeof proposalIssueCategories;

export type ProposalSummaryIssue = {
  category: Category;
  title: string;
  location: string;
  description: string;
  recommendation: string;
  verification: string;
  confirmation: string;
  sources: number[];
  files: string[];
};

export type ProposalSummaryGroup = {
  category: Category;
  issue_count: number;
  source_count: number;
};

export type ProposalSummarySource = {
  n: number;
  title: string;
  has_annotation?: boolean;
  has_scene?: boolean;
};
export type ProposalSummaryFile = { id: string; path: string; label?: string };

export const demoProposalSummary = {
  overview: '示例汇总了收货登记与历史记录两个页面的反馈，涉及搜索、填写表单、字段文案和导出范围。另有一条测试留言需要核对。',
  sources: [
    { n: 1, title: '示例提议 · 历史记录搜索' },
    { n: 2, title: '示例提议 · 收货登记表单' },
    { n: 3, title: '示例提议 · 历史记录操作' },
    { n: 4, title: '示例提议 · 测试留言' },
  ],
  files: [
    { id: 'records', path: '收货原型/records.html' },
    { id: 'register', path: '收货原型/register.html' },
  ],
  groups: [
    { category: 'functional_issue', issue_count: 2, source_count: 2 },
    { category: 'usability', issue_count: 1, source_count: 1 },
    { category: 'interface_copy', issue_count: 1, source_count: 1 },
    { category: 'feature_rule', issue_count: 1, source_count: 1 },
    { category: 'irrelevant', issue_count: 1, source_count: 1 },
  ] satisfies ProposalSummaryGroup[],
  issues: [
    {
      category: 'functional_issue', title: '清空关键词后仍显示搜索结果', location: '历史记录 · 搜索框',
      description: '搜索后点击清除按钮，输入框清空，但列表仍保留上一次的匹配结果。',
      recommendation: '清除关键词时重新查询第一页，并保留其余筛选条件。',
      verification: '按单号搜索后清除关键词，确认列表回到其余筛选条件下的第一页。',
      confirmation: '', sources: [1, 3], files: ['records'],
    },
    {
      category: 'functional_issue', title: '切换筛选后列表停留在原页', location: '历史记录 · 分页',
      description: '在第二页切换处理状态后，列表仍请求第二页，少量结果时出现空白。',
      recommendation: '切换筛选条件时从第一页重新加载。',
      verification: '在第二页选择仅有一页结果的状态，确认能显示匹配记录。',
      confirmation: '', sources: [3], files: ['records'],
    },
    {
      category: 'usability', title: '填写失败后难以找到出错字段', location: '收货登记 · 表单',
      description: '提交后只显示顶部提示，字段较多时需要逐项查找。',
      recommendation: '在对应字段下显示提示，并聚焦首个出错字段。',
      verification: '清空两个必填项后提交，确认两处均显示提示，键盘焦点进入第一处。',
      confirmation: '', sources: [2], files: ['register'],
    },
    {
      category: 'interface_copy', title: '数量字段缺少单位', location: '收货登记 · 数量',
      description: '表单仅显示「数量」，填写者无法判断应按件还是按箱填写。',
      recommendation: '在数量字段旁显示项目约定的计量单位。',
      verification: '检查创建和编辑表单均显示相同单位。',
      confirmation: '请确认历史记录的单位是否与新单据一致。', sources: [2], files: ['register'],
    },
    {
      category: 'feature_rule', title: '导出沿用当前筛选', location: '历史记录 · 导出',
      description: '使用者希望按筛选结果汇总，现有导出范围未说明。',
      recommendation: '导出当前筛选下的全部匹配记录，并在按钮旁说明范围。',
      verification: '应用状态筛选后导出，核对文件包含各分页内的匹配记录。',
      confirmation: '请确认导出权限和最大记录数。', sources: [3], files: ['records'],
    },
    {
      category: 'irrelevant', title: '仅包含测试留言', location: '无对应原型位置',
      description: '内容为「测试一下能否提交」，未描述异常或明确诉求。',
      recommendation: '核对来源。如果确认为测试留言，可以结束处理。',
      verification: '', confirmation: '', sources: [4], files: [],
    },
  ] satisfies ProposalSummaryIssue[],
};
