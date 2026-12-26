function amount(value) {
  const n = Number(value);
  return Number.isFinite(n) && n > 0 ? "¥" + n.toFixed(2) : null;
}

export function budgetNotice(policy) {
  const week = amount(policy?.weekly_limit);
  const month = amount(policy?.monthly_limit);
  const weekly = week
    ? `同一期所有栏目共享 ${week}，分析和去重都计入该期预算。`
    : "暂未获取每期预算，请刷新后核对。";
  if (month) return weekly + `每月另设 ${month} 上限。`;
  return policy?.monthly_limit === null ? weekly + "月度仅统计费用。" : weekly;
}

export function analysisLabel(count) {
  return count > 0 ? `分析所选周（共 ${count} 个栏目）` : "暂无启用的栏目";
}
